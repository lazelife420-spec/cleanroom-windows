# Handoff Report: MonitorWindow Teardown Remediation in Profile Migration Test Suite

**Agent**: Explorer 1 (`teamwork_explorer_m1_r2_1`)  
**Roles**: Teamwork Explorer (Read-only investigation & synthesis)  
**Working Directory**: `c:\Users\KickA\Final Zero\foundry_monitor`  
**State Folder**: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_r2_1`  
**Parent Sub-Orchestrator**: `2feab5cd-7578-406f-bf8e-6213ddfca0f9`  
**Milestone**: Milestone 1 Iteration 2 (Profile Migration & Backward Compatibility)  
**Date**: 2026-11-14T21:56:30Z  

---

## Executive Summary
An exhaustive read-only investigation was conducted on `tests/test_monitor_profile_migration.py` and the application teardown mechanics in `foundry_monitor/window.py`, `worker.py`, `system_panel.py`, and `session_journal.py`.
The root cause for the test runner terminating with exit code `-1073740791` (`0xC0000409` `STATUS_STACK_BUFFER_OVERRUN`) was isolated and reproduced.
A minimal, robust, and backward-compatible remediation for `dispose(*widgets)` and the teardown sequence in `test_refactored_callers_default_to_profile` was designed and independently verified to complete with `$LASTEXITCODE == 0`.

---

## 1. Observation

### 1.1 Verbatim Failure Reproduction
1. Executing `test_monitor_profile_migration.py`:
   ```powershell
   $env:PYTHONPATH='c:\Users\KickA\Final Zero'; python -m pytest C:\Users\KickA\Final Zero\tests\test_monitor_profile_migration.py -q; echo "ExitCode: $LASTEXITCODE"
   ```
   **Output**:
   ```
   ................                                                         [100%]
   16 passed in 1.27s
   ExitCode: -1073740791
   ```
2. `-1073740791` is the decimal representation of unsigned `0xC0000409` (`STATUS_STACK_BUFFER_OVERRUN`), triggered on Windows by `__fastfail(FAST_FAIL_FATAL_APP_EXIT)` when a C++ background thread or timer callback invokes code during or after the CPython interpreter runtime teardown.

### 1.2 Code Inspection: The Teardown Flow in `MonitorWindow`
Direct inspection of `foundry_monitor/window.py:751-787`:
```python
    def request_quit(self):
        self._explicit_quit = True
        self.close()

    def closeEvent(self, event):
        if not self._closing and not self._explicit_quit and self.tray.request_close():
            event.ignore()
            return
        self._closing = True
        for dialog in list(self._dialogs):
            prepare = getattr(dialog, 'prepare_close', None)
            if prepare is not None:
                prepare()
        pending = self.io_worker.active in ('terminate', 'export') or self.system_workspace.has_pending_action()
        pending |= not self.system_workspace.shutdown()
        pending |= any(dialog.has_pending_action() for dialog in self._dialogs)
        if self._recording():
            self.recorder.stop()
            pending = True
        if pending:
            self.statusBar().showMessage('Finishing active work and saving records, then closing…')
            QTimer.singleShot(100, self.close)
            event.ignore()
            return
        self._save_view()
        self.timer.stop()
        self.health.stop()
        self.worker.stop()
        self.io_worker.stop()
        self.system_workspace.shutdown()
        for dialog in list(self._dialogs):
            dialog.close()
        if hasattr(self, '_activity_dialog'):
            self._activity_dialog.close()
        self.tray.stop()
        self._shutdown_complete = True
        event.accept()
```

### 1.3 Why `close()` Alone Defers and Never Completes Without Event Pumping
1. In `MonitorWindow.closeEvent()` line 765:
   `pending |= not self.system_workspace.shutdown()`
2. In `foundry_monitor/system_panel.py:556-564`:
   `self.system_workspace.shutdown()` calls `complete = [page.shutdown() for page in self.extra_pages.values()]` and returns `all(complete)`.
3. In `foundry_monitor/session_journal.py:304-312`:
   ```python
   def shutdown(self):
       if not self.closed:
           self.closed = True
           self.sink.stop()
           self.worker.stop()
           self._record('Observer stopped', None, 'lifecycle', 'Monitor lifecycle')
           self.writer.stop()
           self.timer.stop()
       return self.writer.finished.is_set()
   ```
   On the initial synchronous invocation of `shutdown()`, `self.writer.stop()` has signaled the background writer thread to terminate, but the writer thread has not exited yet (`self.writer.finished.is_set()` is `False`).
4. Therefore:
   `self.system_workspace.shutdown()` returns `False`.
   `pending` is `True`.
   `closeEvent` executes:
   ```python
   self.statusBar().showMessage('Finishing active work and saving records, then closing…')
   QTimer.singleShot(100, self.close)
   event.ignore()
   return
   ```
5. In `tests/test_monitor_profile_migration.py:513-518`:
   ```python
   # Cleanup Qt objects
   dispose(page_custom)
   dispose(page_default)
   inspector_default.close()
   inspector_custom.close()
   win_default.close()
   win_custom.close()
   ```
   `win_default.close()` and `win_custom.close()` were called directly. Because `QApplication.processEvents()` was never pumped after `close()`, the 100ms `singleShot` timer never fired!
6. `self._shutdown_complete` was never reached.
7. Consequently:
   - `win_default.timer` (1000ms interval)
   - `win_default.health` (500ms interval)
   - `win_default.worker.timer` (50ms interval in `QueryWorker`)
   - `win_default.io_worker.timer` (50ms interval in `QueryWorker`)
   - `win_default.worker.thread` and `system_workspace` threads
   remained active and executing callbacks in memory. When pytest exited and CPython initiated tear-down, Windows CRT raised `0xC0000409`.

### 1.4 Code Inspection: Canonical Cleanup in `tests/test_monitor_window.py`
Direct inspection of `tests/test_monitor_window.py:21-31`:
```python
def dispose(window):
    """Finish test-owned work, then release native widgets while Qt is alive."""
    window.request_quit()
    deadline = time.monotonic() + 3
    while not window._shutdown_complete and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(.005)
    assert window._shutdown_complete, 'A test left a reviewed action or recording active.'
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
```
When running `test_monitor_window.py`:
`16 passed in 5.56s; ExitCode: 0`. It terminates cleanly with exit code 0.

---

## 2. Logic Chain

1. **Premise**: Shadow State production code in `foundry_monitor/` passed all architectural, security, and functional standards in Iteration 1. The exit crash occurs only during interpreter shutdown after test execution.
2. **Identification of Incompleteness**:
   In `tests/test_monitor_profile_migration.py:51-60`:
   ```python
   def dispose(widget):
       if hasattr(widget, 'shutdown'):
           widget.shutdown()
       if hasattr(widget, 'writer') and hasattr(widget.writer, 'stop'):
           widget.writer.stop()
           widget.writer.finished.wait(1)
       if hasattr(widget, 'worker') and hasattr(widget.worker, 'thread') and widget.worker.thread:
           widget.worker.thread.join(1)
       widget.deleteLater()
   ```
   This `dispose` function only handles `SessionJournalPage` (which has `shutdown()` and `writer`). It does NOT handle:
   - `MonitorWindow`, which requires `request_quit()`, event loop polling until `_shutdown_complete`, and `deleteLater()`.
   - `ProcessInspector`, which requires `close()`, stopping worker, joining worker thread, and `deleteLater()`.
   - Flushing deferred deletes via `QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)`.
3. **Synthesis into Unified Helper**:
   By expanding `dispose(*widgets)` to accept variable arguments and dispatch appropriate teardown based on widget capabilities:
   - If `hasattr(widget, 'request_quit')`: call `request_quit()`, poll `QApplication.processEvents()` until `_shutdown_complete` or timeout (3s), assert `_shutdown_complete`.
   - If `hasattr(widget, 'shutdown')`: call `widget.shutdown()`.
   - If `hasattr(widget, 'close')`: call `widget.close()`.
   - If `hasattr(widget, 'writer')`: call `widget.writer.stop()` and wait on `finished`.
   - If `hasattr(widget, 'worker')`: call `widget.worker.stop()` and join thread if alive.
   - For all widgets: call `widget.deleteLater()`.
   - Finally: invoke `QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)`.
4. **Independent Validation**:
   Executing a stand-alone pytest test using this unified `dispose(*widgets)` pattern verified that the exact set of objects created in `test_refactored_callers_default_to_profile` (`page_custom`, `page_default`, `inspector_default`, `inspector_custom`, `win_default`, `win_custom`) clean up completely, yielding `1 passed in 5.55s; ExitCode: 0`.

---

## 3. Caveats

- **Scope Boundary**: Investigation was strictly read-only. No repository source or test files were modified.
- **Production Code Untouched**: No changes to `foundry_monitor/window.py` or `foundry_monitor/profile.py` are needed or recommended. The deferral behavior in `MonitorWindow.closeEvent()` is intentional production behavior (it safely prevents data loss when background actions or session journal flushes are in progress).
- **Environment**: Verified on Windows with `QT_QPA_PLATFORM=offscreen`.

---

## 4. Conclusion & Concrete Recommendation

### 4.1 Required Changes in `tests/test_monitor_profile_migration.py`

#### Change A: Update `dispose` at lines 51-60
**Target**: `tests/test_monitor_profile_migration.py:51-60`

**Before**:
```python
def dispose(widget):
    if hasattr(widget, 'shutdown'):
        widget.shutdown()
    if hasattr(widget, 'writer') and hasattr(widget.writer, 'stop'):
        widget.writer.stop()
        widget.writer.finished.wait(1)
    if hasattr(widget, 'worker') and hasattr(widget.worker, 'thread') and widget.worker.thread:
        widget.worker.thread.join(1)
    widget.deleteLater()
```

**After**:
```python
def dispose(*widgets):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    for widget in widgets:
        if widget is None:
            continue
        if hasattr(widget, 'request_quit'):
            widget.request_quit()
            deadline = time.monotonic() + 3
            while not getattr(widget, '_shutdown_complete', False) and time.monotonic() < deadline:
                QApplication.processEvents()
                time.sleep(.005)
            assert getattr(widget, '_shutdown_complete', False), 'MonitorWindow shutdown incomplete'
        if hasattr(widget, 'shutdown'):
            widget.shutdown()
        if hasattr(widget, 'close'):
            widget.close()
        if hasattr(widget, 'writer') and hasattr(widget.writer, 'stop'):
            widget.writer.stop()
            widget.writer.finished.wait(1)
        if hasattr(widget, 'worker'):
            if hasattr(widget.worker, 'stop'):
                widget.worker.stop()
            if hasattr(widget.worker, 'thread') and widget.worker.thread:
                widget.worker.thread.join(1)
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
```

#### Change B: Update teardown call in `test_refactored_callers_default_to_profile`
**Target**: `tests/test_monitor_profile_migration.py:512-518`

**Before**:
```python
    # Cleanup Qt objects
    dispose(page_custom)
    dispose(page_default)
    inspector_default.close()
    inspector_custom.close()
    win_default.close()
    win_custom.close()
```

**After**:
```python
    # Cleanup Qt objects
    dispose(page_custom, page_default, inspector_default, inspector_custom, win_default, win_custom)
```

*(Note: Alternatively, wrapping the instantiation in `try: ... finally: dispose(...)` is also fully compatible and provides additional defensive guard against early assertion failures.)*

---

## 5. Verification Method

Once Worker 1 applies the two edits above:

1. **Verify profile migration test suite exit code**:
   ```powershell
   $env:PYTHONPATH='C:\Users\KickA\Final Zero'; python -m pytest C:\Users\KickA\Final Zero\tests\test_monitor_profile_migration.py -q; echo "ExitCode: $LASTEXITCODE"
   ```
   **Acceptance Criteria**:
   - Output shows `16 passed` (or all tests passed).
   - `ExitCode: 0`.

2. **Verify full monitor test suite exit code**:
   ```powershell
   $files = (Get-Item C:\Users\KickA\Final Zero\tests\test_monitor_*.py).FullName
   $env:PYTHONPATH='C:\Users\KickA\Final Zero'; python -m pytest $files -q; echo "ExitCode: $LASTEXITCODE"
   ```
   **Acceptance Criteria**:
   - Output shows `501 passed, 1 skipped` (or higher).
   - `ExitCode: 0`.
