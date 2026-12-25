## 2026-11-14T22:00:04Z
You are Worker 1 for Milestone 1 Iteration 2 (Profile Migration & Backward Compatibility) of Shadow State qualification.

Working Directory: c:\Users\KickA\Final Zero\foundry_monitor
State Folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_r2_1

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

MANDATORY READING:
1. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md (Read this FIRST!)
2. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\SCOPE.md
3. c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md
4. Explorer 1 R2 Handoff (Root Cause & Teardown Fix Specification):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_r2_1\handoff.md
5. Explorer 2 R2 Handoff (Window Teardown Repo Conventions):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_r2_2\handoff.md
6. Explorer 3 R2 Handoff (Exit Code Verification Strategy):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_r2_3\handoff.md

WRITE OWNERSHIP (Exclusively owned file):
- `tests/test_monitor_profile_migration.py`
DO NOT MODIFY ANY OTHER CODEBASE OR TEST FILES. All production files in `foundry_monitor/` are 100% verified and approved.

TASKS TO EXECUTE:
1. In `tests/test_monitor_profile_migration.py`, update `dispose(widget)` at lines 51-60 to be a variadic polymorphic helper `dispose(*widgets)` per Explorer 1 & 2's specification:
   ```python
   def dispose(*widgets):
       """Polymorphically teardown Qt widgets, worker threads, and windows cleanly."""
       from PySide6.QtCore import QCoreApplication, QEvent
       from PySide6.QtWidgets import QApplication
       qapp = QApplication.instance()
       for widget in widgets:
           if widget is None:
               continue
           if hasattr(widget, 'request_quit'):
               widget.request_quit()
               deadline = time.monotonic() + 3
               while not getattr(widget, '_shutdown_complete', False) and time.monotonic() < deadline:
                   if qapp:
                       qapp.processEvents()
                   time.sleep(0.005)
               assert getattr(widget, '_shutdown_complete', True), f'{widget} failed to shut down cleanly'
           if hasattr(widget, 'shutdown'):
               widget.shutdown()
           if hasattr(widget, 'writer') and hasattr(widget.writer, 'stop'):
               widget.writer.stop()
               if hasattr(widget.writer, 'finished'):
                   widget.writer.finished.wait(1)
           if hasattr(widget, 'worker') and hasattr(widget.worker, 'thread') and widget.worker.thread:
               widget.worker.thread.join(1)
           if hasattr(widget, 'close') and not getattr(widget, '_shutdown_complete', False):
               widget.close()
           widget.deleteLater()
       QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
       if qapp:
           qapp.processEvents()
   ```
2. In `test_refactored_callers_default_to_profile` in `tests/test_monitor_profile_migration.py`, wrap widget assertions in a `try...finally: dispose(page_custom, page_default, inspector_default, inspector_custom, win_default, win_custom)`.
3. Execute verification:
   - Run targeted test suite:
     `$env:PYTHONPATH='C:\Users\KickA\Final Zero'; $env:QT_QPA_PLATFORM='offscreen'; python -m pytest tests/test_monitor_profile_migration.py -q; Write-Host "ExitCode: $LASTEXITCODE"`
     Confirm ExitCode is strictly 0.
   - Run the fast-fail probe:
     `$env:PYTHONPATH='C:\Users\KickA\Final Zero'; $env:QT_QPA_PLATFORM='offscreen'; python -m pytest tests/test_monitor_dumps.py tests/test_monitor_profile_migration.py -q; Write-Host "ExitCode: $LASTEXITCODE"`
     Confirm ExitCode is strictly 0.
   - Run the full 29-module monitor test suite:
     `$files = (Get-Item tests/test_monitor_*.py).FullName; $env:PYTHONPATH='C:\Users\KickA\Final Zero'; $env:QT_QPA_PLATFORM='offscreen'; python -m pytest $files -q; Write-Host "ExitCode: $LASTEXITCODE"`
     Confirm 501+ passed, 1 skipped, and ExitCode is strictly 0.

REPORTING:
Write your complete handoff report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_r2_1\handoff.md`.
Document the diff, exact commands executed, test outputs, and exit codes.
When done, notify parent (2feab5cd-7578-406f-bf8e-6213ddfca0f9) via send_message.
