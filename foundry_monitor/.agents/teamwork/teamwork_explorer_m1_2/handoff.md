# Handoff Report: Profile Path Caller Sites & Backward Compatibility Analysis (Milestone 1)

## 1. Observation

### 1.1 Direct Repository Scan Observations
A recursive search across `c:\Users\KickA\Final Zero\foundry_monitor\` for `FoundryMonitor`, `LOCALAPPDATA`, and profile artifact names (`preferences.json`, `actions.jsonl`, `session-events.jsonl`, `view-layout.json`) yielded the following exact references:

```
.\preferences.py:19:    return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'
.\window.py:44:        self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')
.\process_panel.py:156:        self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'
.\service_control.py:27:    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'
.\session_journal.py:205:        self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')
.\system_panel.py:300:            self.extra_pages['session_journal'] = SessionJournalPage(self, path=profile / 'sessions.jsonl' if profile else None)
.\dumps.py:459:    workspace = root / ('FoundryMonitorDumpAcceptance-' + uuid4().hex)
.\dumps.py:461:    journal = workspace / 'actions.jsonl'
.\system_acceptance.py:15:    if not re.fullmatch(r'FoundryMonitorAcceptance-[0-9a-f]{32}', name):
.\system_acceptance.py:75:    name = 'FoundryMonitorAcceptance-' + uuid4().hex
.\app.py:93:        os.environ['LOCALAPPDATA'] = str(isolated / 'Profile')
.\app.py:117:    guard = InstallationGuard(names=('FoundryMonitor.Desktop', r'Global\FoundryMonitor.Desktop'))
.\runtime_gate.py:86:    os.environ['LOCALAPPDATA'] = str(profile/'Local')
```

### 1.2 Detailed Inspection of the 5 Target Focus Files

#### 1. `foundry_monitor/preferences.py`
- **Location**: `c:\Users\KickA\Final Zero\foundry_monitor\preferences.py`
- **Lines 18–19**:
  ```python
  def preference_path():
      return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'
  ```
- **Lines 59–60**:
  ```python
  def load_preferences(path=None):
      path = Path(path or preference_path())
  ```
- **Lines 71–72**:
  ```python
  def save_preferences(raw, path=None):
      path = Path(path or preference_path())
  ```
- **Callers Observed**:
  - `foundry_monitor/tray.py:27-28`: Imports `preference_path`, `load_preferences`, `save_preferences`.
  - `foundry_monitor/tray.py:563-564`:
    ```python
    self.window, self.path = window, Path(prefs_path or preference_path())
    self.settings, self.preference_warning = load_preferences(self.path)
    ```
  - `foundry_monitor/qa.py:72, 76, 80`: Calls `load_preferences(window.profile / 'preferences.json')`.
  - `tests/test_monitor_tray.py:8, 73, 76, 80, 93`: Calls `save_preferences(..., path=tmp_path / 'preferences.json')` and `load_preferences(path)`.

#### 2. `foundry_monitor/window.py`
- **Location**: `c:\Users\KickA\Final Zero\foundry_monitor\window.py`
- **Lines 35 & 44**:
  ```python
  class MonitorWindow(QMainWindow):
      def __init__(self, *, sampler=None, focus_exe=None, enable_tray=True, profile_dir=None):
          ...
          self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')
  ```
- **Downstream Path Uses within `window.py`**:
  - Line 230: `self.tray = MonitorTray(self, prefs_path=self.profile / 'preferences.json', enable_tray=enable_tray)`
  - Line 540: `dialog = ProcessInspector(self, identity, journal=self.profile / 'actions.jsonl')`
  - Line 573: `self._track_dialog(DumpDialog(self, identity, journal=self.profile / 'actions.jsonl'))`
  - Line 590: `self.io_worker.submit('terminate', lambda cancel: recorded_action(identity, 'terminate', None, self.profile / 'actions.jsonl'))`
  - Line 663: `self._activity_dialog = ActivityDialog(self.profile / 'actions.jsonl', self)`
  - Line 671: `path = self.profile / 'view-layout.json'`
  - Line 734: `path = self.profile / 'view-layout.json'`
- **Callers Observed**:
  - `foundry_monitor/app.py:105`: `window = MonitorWindow(focus_exe=args.focus_exe)` (default `profile_dir=None`).
  - `foundry_monitor/runtime_gate.py:92`: `window = MonitorWindow(...)`.
  - `scripts/monitor_process_view_probe.py:74`: `widget = window.MonitorWindow(profile_dir=Path(os.environ['LOCALAPPDATA']) / 'Monitor')`.
  - `tests/test_monitor_window.py:39, 55, 93, 107, 117, 133, 150, 176, 209, 222, 235, 259, 297, 305, 314`:
    Across all 15 tests, calls `MonitorWindow(enable_tray=False, profile_dir=tmp_path)`.
  - `tests/test_monitor_process_lifecycle.py:50`: Tests mock `owner.profile = tmp_path` with `MonitorWindow.inspect_selected(owner)` and `MonitorWindow.capture_identity_dump(owner)`.

#### 3. `foundry_monitor/process_panel.py`
- **Location**: `c:\Users\KickA\Final Zero\foundry_monitor\process_panel.py`
- **Lines 153–156**:
  ```python
  class ProcessInspector(SurfaceFrame):
      def __init__(self, parent, identity, *, auto_start=True, journal=None):
          super().__init__(parent)
          self.identity = identity
          self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'
  ```
- **Line 418**:
  ```python
  accepted = self._submit('action', lambda cancel: recorded_action(self.identity, action, value, self.journal, reviewed_tree=plan))
  ```
- **Callers Observed**:
  - `foundry_monitor/window.py:540`: `ProcessInspector(self, identity, journal=self.profile / 'actions.jsonl')`.
  - `foundry_monitor/qa.py:188`: `ProcessInspector(window, self.identity, auto_start=False, journal=window.profile / 'actions.jsonl')`.
  - `tests/test_monitor_process_lifecycle.py:26`: `ProcessInspector(None, identity, journal=tmp_path / 'actions.jsonl', auto_start=False)`.
  - `tests/test_monitor_process_tools.py:335`: `ProcessInspector(None, identity, auto_start=False, journal=tmp_path / 'actions.jsonl')`.
  - `tests/test_monitor_process_tools.py:354, 393, 431`: `ProcessInspector(None, identity, auto_start=False)` (relies on default `journal=None`).

#### 4. `foundry_monitor/service_control.py`
- **Location**: `c:\Users\KickA\Final Zero\foundry_monitor\service_control.py`
- **Lines 26–27**:
  ```python
  def default_journal():
      return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'
  ```
- **Lines 113, 128**:
  ```python
  def recorded_service_action(reviewed, action, *, journal=None, controller=None,
                              critical_check=windows_critical_process, cancel=None,
                              timeout=30, clock=time.monotonic, sleep=time.sleep):
      ...
      path = Path(journal or default_journal())
  ```
- **Callers Observed**:
  - `foundry_monitor/system_panel.py:14, 238, 460`:
    Imports `recorded_service_action`.
    Line 460 calls `self.action(data, action, cancel=cancel)` without passing `journal`, relying on `default_journal()`.
  - `foundry_monitor/system_acceptance.py:73, 104, 108, 113, 119`: Passes `journal = workspace / 'actions.jsonl'`.
  - `tests/test_monitor_system_tools.py:82, 91, 101, 116, 126, 136, 146, 163, 175`: Passes `journal = tmp_path / 'actions.jsonl'`.

#### 5. `foundry_monitor/session_journal.py`
- **Location**: `c:\Users\KickA\Final Zero\foundry_monitor\session_journal.py`
- **Lines 203–206**:
  ```python
  class SessionJournalPage(SurfaceFrame):
      def __init__(self, parent=None, *, path=None, sink_factory=SessionEventSink, inventory=None):
          super().__init__('vault', parent)
          self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')
  ```
- **Callers Observed**:
  - `foundry_monitor/system_panel.py:297, 300`:
    ```python
    profile = getattr(parent, 'profile', None)
    self.extra_pages['session_journal'] = SessionJournalPage(self, path=profile / 'sessions.jsonl' if profile else None)
    ```
  - `tests/test_monitor_session_journal.py:89, 156`:
    Line 89: `page = SessionJournalPage(path=path, sink_factory=Sink, inventory=...)` (where `path = tmp_path / 'sessions.jsonl'`).
    Line 156: `page = SessionJournalPage(path=tmp_path / 'journal.jsonl', sink_factory=Sink, inventory=...)`.
  - `tests/test_monitor_window.py:188`: Tests `window.system_workspace.extra_pages['session_journal'].writer.finished.wait(2)`.
  - `foundry_monitor/qa.py:90`: Inspects `session = system.extra_pages['session_journal']`.

### 1.3 Inspection of Additional Modules in `foundry_monitor/`
- **`foundry_monitor/system_panel.py`**:
  - Line 298–300: In `SystemWorkspace.__init__`:
    Currently sets `path=profile / 'sessions.jsonl' if profile else None`.
    Discrepancy: `session_journal.py` defaults to `session-events.jsonl`, and `SCOPE.md` interface contract defines `session_journal_path() -> Path: Returns profile_dir() / 'session-events.jsonl'`.
- **`foundry_monitor/diagnostics_panel.py`**:
  - Lines 20–22: `DumpDialog.__init__(parent, identity, *, journal, auto_start=True, operation=recorded_dump)` requires `journal`.
  - `window.py:573` passes `journal=self.profile / 'actions.jsonl'`.
- **`foundry_monitor/activity.py`**:
  - Lines 14, 43: `read_activity(path)` and `ActivityDialog(path, parent=None)`.
  - `window.py:663` passes `self.profile / 'actions.jsonl'`.
- **`foundry_monitor/process_tools.py`**:
  - Lines 118, 145: Deliberately raises `ValueError('An activity journal is required before a process action.')` if `journal is None`. Tests verify this failure mode.
- **`foundry_monitor/app.py`**:
  - Under `--smoke-test`, sets `os.environ['LOCALAPPDATA'] = str(isolated / 'Profile')`. When `MonitorWindow()` is initialized without `profile_dir`, it automatically creates and resolves `(isolated / 'Profile') / 'ShadowState'`.

### 1.4 Test Suite Baseline Execution
Command executed:
`$files = Get-ChildItem ..\tests\test_monitor_*.py | ForEach-Object { $_.FullName }; $env:PYTHONPATH='C:\Users\KickA\Final Zero'; pytest $files -q`
Result:
`487 passed, 1 skipped in 31.38s` (488 total tests across all 28 monitor modules; the single skip is offscreen GUI platform in session journal).

---

## 2. Logic Chain

1. **Root Cause of Legacy Path Leaks**:
   Hardcoded references to `'FoundryMonitor'` and hardcoded paths combining `os.environ.get('LOCALAPPDATA')` with `'FoundryMonitor'` exist at five primary sites:
   - `preferences.py:19`
   - `window.py:44`
   - `process_panel.py:156`
   - `service_control.py:27`
   - `session_journal.py:205`
   Additionally, `system_panel.py:300` uses an inconsistent filename `'sessions.jsonl'` when `profile` is present.

2. **Interface Contract Alignment**:
   `foundry_monitor/profile.py` is the centralized subsystem designed in Milestone 1 to govern:
   - `profile_dir() -> Path`: Resolves `%LOCALAPPDATA%/ShadowState`, triggers atomic non-destructive migration from `%LOCALAPPDATA%/FoundryMonitor`, ensures directory existence.
   - `preference_path() -> Path`: Returns `profile_dir() / 'preferences.json'`.
   - `action_journal_path() -> Path`: Returns `profile_dir() / 'actions.jsonl'`.
   - `session_journal_path() -> Path`: Returns `profile_dir() / 'session-events.jsonl'`.

3. **Delegation Mechanism**:
   By replacing the direct fallback constructions in `preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, and `session_journal.py` with calls to these `profile.py` functions, all components automatically adopt `%LOCALAPPDATA%/ShadowState` and benefit from atomic migration.

4. **Backward Compatibility & Regression Invariance**:
   - `test_monitor_window.py` (15 tests) instantiates `MonitorWindow(enable_tray=False, profile_dir=tmp_path)`. If `profile_dir` is not respected or overridden, test isolation is broken and tests fail.
   - `test_monitor_system_tools.py`, `test_monitor_process_tools.py`, `test_monitor_process_lifecycle.py`, and `test_monitor_dumps.py` supply explicit `journal=tmp_path / 'actions.jsonl'`.
   - `test_monitor_tray.py` supplies explicit `path=tmp_path / 'preferences.json'`.
   - `test_monitor_session_journal.py` supplies explicit `path=tmp_path / 'sessions.jsonl'`.
   Therefore, each caller signature MUST maintain its existing optional path parameters (`profile_dir=None`, `journal=None`, `path=None`, `prefs_path=None`). The `profile.py` functions must be invoked ONLY as the fallback when the parameter is `None` or omitted.

5. **Signature Preservation**:
   Any public helper function currently exported (e.g. `preferences.preference_path()`, `service_control.default_journal()`) MUST remain exported with an identical signature, delegating internally to `profile.py`. This ensures third-party callers, sibling modules, or tests importing these functions continue to work seamlessly.

---

## 3. Caveats

1. **Branding Leaks (Milestone 2)**:
   Window titles (e.g. `Foundry Monitor — ...` in `process_panel.py:157`, `diagnostics_panel.py:24`, `activity.py:46`) and mutex strings in `app.py:117` (`FoundryMonitor.Desktop`) were observed during this survey. These are string branding issues assigned to Milestone 2 (Feature 45 / Brand Decoupling), not profile path resolution.
2. **Acceptance Test Service Fixture Names**:
   Internal test fixture identifiers (`FoundryMonitorAcceptance-...` in `system_acceptance.py` and `FoundryMonitorDumpAcceptance-...` in `dumps.py`) are temporary in-memory test fixture names and do not reference disk profile directories.
3. **Packaging Scripts**:
   Packaging verification scripts in `scripts/` reference executable names (`FoundryMonitor.exe` vs `ShadowState.exe`), which is tracked under Milestone 3 (Multi-Workspace Polish & Packaging Parity).

---

## 4. Conclusion & Refactoring Plan

All existing callers in `foundry_monitor` must be refactored as follows upon implementation of `foundry_monitor/profile.py`:

### Refactoring Plan by File

#### 1. `foundry_monitor/preferences.py`
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import preference_path as profile_preference_path
  ```
- **Function Update**:
  ```python
  # Before:
  def preference_path():
      return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'

  # After:
  def preference_path() -> Path:
      return profile_preference_path()
  ```
- **`load_preferences` & `save_preferences`**:
  Retain existing implementation:
  ```python
  def load_preferences(path=None):
      path = Path(path or preference_path())
      ...
  def save_preferences(raw, path=None):
      path = Path(path or preference_path())
      ...
  ```
- **Backward Compatibility**:
  Calling `preference_path()` returns `%LOCALAPPDATA%/ShadowState/preferences.json`.
  Calling `load_preferences(custom_path)` or `save_preferences(raw, custom_path)` preserves the exact custom path.

#### 2. `foundry_monitor/window.py`
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import profile_dir as canonical_profile_dir
  ```
- **Constructor Update (`MonitorWindow.__init__`)**:
  ```python
  # Before (line 44):
  self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')

  # After:
  self.profile = Path(profile_dir) if profile_dir else canonical_profile_dir()
  ```
- **Downstream Usages**:
  All existing references in `window.py`:
  - `self.profile / 'preferences.json'` (line 230)
  - `self.profile / 'actions.jsonl'` (lines 540, 573, 590, 663)
  - `self.profile / 'view-layout.json'` (lines 671, 734)
  remain untouched and automatically inherit the canonical path `%LOCALAPPDATA%/ShadowState` (or `tmp_path` during tests).
- **Backward Compatibility**:
  When `profile_dir` is passed (e.g. `MonitorWindow(profile_dir=tmp_path)` in `test_monitor_window.py`), `self.profile` is set directly to `Path(tmp_path)`.

#### 3. `foundry_monitor/process_panel.py`
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import action_journal_path
  ```
- **Constructor Update (`ProcessInspector.__init__`)**:
  ```python
  # Before (line 156):
  self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'

  # After:
  self.journal = Path(journal) if journal else action_journal_path()
  ```
- **Backward Compatibility**:
  When `journal` is passed (`journal=tmp_path / 'actions.jsonl'`), `Path(journal)` is preserved.
  When `journal` is None (`test_monitor_process_tools.py:354`), `action_journal_path()` returns `%LOCALAPPDATA%/ShadowState/actions.jsonl`.

#### 4. `foundry_monitor/service_control.py`
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import action_journal_path
  ```
- **Function Update**:
  ```python
  # Before (lines 26–27):
  def default_journal():
      return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'

  # After:
  def default_journal() -> Path:
      return action_journal_path()
  ```
- **`recorded_service_action`**:
  Retain existing implementation:
  ```python
  def recorded_service_action(reviewed, action, *, journal=None, ...):
      ...
      path = Path(journal or default_journal())
  ```
- **Backward Compatibility**:
  `default_journal()` remains exported and functional.
  Custom `journal` parameters in `test_monitor_system_tools.py` continue to be honored.

#### 5. `foundry_monitor/session_journal.py`
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import session_journal_path
  ```
- **Constructor Update (`SessionJournalPage.__init__`)**:
  ```python
  # Before (line 205):
  self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')

  # After:
  self.path = Path(path or session_journal_path())
  ```
- **Backward Compatibility**:
  Custom `path` parameters in `test_monitor_session_journal.py` (e.g. `path=tmp_path / 'sessions.jsonl'`) continue to be honored.

#### 6. `foundry_monitor/system_panel.py` (Additional Caller Refinement)
- **Imports to Add**:
  ```python
  from foundry_monitor.profile import session_journal_path
  ```
- **Update in `SystemWorkspace.__init__`**:
  ```python
  # Before (line 300):
  self.extra_pages['session_journal'] = SessionJournalPage(self, path=profile / 'sessions.jsonl' if profile else None)

  # After:
  journal_path = (profile / 'session-events.jsonl') if profile else session_journal_path()
  self.extra_pages['session_journal'] = SessionJournalPage(self, path=journal_path)
  ```
- **Benefit**:
  Aligns `system_panel.py` with `session_journal.py`'s canonical filename `'session-events.jsonl'` and `profile.session_journal_path()`.

#### 7. `foundry_monitor/diagnostics_panel.py` & `foundry_monitor/activity.py` (Optional Defensive Refinements)
- In `diagnostics_panel.py:20`: Allow optional `journal=None` defaulting to `action_journal_path()`.
- In `activity.py:43`: Allow optional `path=None` defaulting to `action_journal_path()`.

---

## 5. Verification Method

To independently verify this analysis and ensure zero regressions across the codebase:

### 1. File Inspection
Inspect each file and verify exact line numbers:
- `view_file preferences.py:18-20`
- `view_file window.py:35-46`
- `view_file process_panel.py:153-158`
- `view_file service_control.py:26-28`
- `view_file session_journal.py:203-207`
- `view_file system_panel.py:297-302`

### 2. Test Suite Execution
Execute the full monitor test suite before and after caller refactoring:
```powershell
$files = Get-ChildItem ..\tests\test_monitor_*.py | ForEach-Object { $_.FullName }
$env:PYTHONPATH='C:\Users\KickA\Final Zero'
pytest $files -q
```
Expected result: **487 passed, 1 skipped** (0 failures, 0 errors).

### 3. Targeted Caller Test Verification
Run targeted tests specifically exercising caller paths:
```powershell
$env:PYTHONPATH='C:\Users\KickA\Final Zero'
pytest ..\tests\test_monitor_window.py ..\tests\test_monitor_tray.py ..\tests\test_monitor_process_lifecycle.py ..\tests\test_monitor_process_tools.py ..\tests\test_monitor_system_tools.py ..\tests\test_monitor_session_journal.py ..\tests\test_monitor_dumps.py -q
```
Expected result: **153 passed, 1 skipped** (0 failures).

### 4. Invalidation Conditions
This analysis is invalidated if:
- Any existing test fails due to a parameter signature change in `MonitorWindow`, `ProcessInspector`, `recorded_service_action`, `load_preferences`, or `SessionJournalPage`.
- A caller fails to resolve `%LOCALAPPDATA%/ShadowState` when running without explicit path arguments.
