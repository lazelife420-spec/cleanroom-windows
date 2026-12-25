# E2E Test Runners & Verification Environment Qualification Report

**Agent:** Test Runners Explorer (`teamwork_explorer_e2e_runners`)  
**Target:** Shadow State (Windows Process & System Inspector)  
**Date:** 2026-11-14T21:31:00Z  
**Working Directory:** `c:\Users\KickA\Final Zero\foundry_monitor`  
**Repository Root:** `c:\Users\KickA\Final Zero`  
**Artifact Baseline:** `dist\ShadowState\ShadowState.exe` (SHA-256: `11081130045a88f181786b8c9b77937c80c8a2f499bfb5bfb768241f9d1c5f6f`)

---

## 1. Observation

### 1.1 Python Execution Environment & Virtualenv State
- Local virtualenv at `c:\Users\KickA\Final Zero\.venv`:
  - Python version: `Python 3.15.0a8` (`.venv\Scripts\python.exe`)
  - Running `.venv\Scripts\python.exe -m pytest --version` returned exit code 1 with: `No module named pytest`.
- System Python at `C:\Python313\python.exe`:
  - Python version: `Python 3.13.2`
  - Pytest executable: `C:\Python313\Scripts\pytest.exe` / `C:\Python313\python.exe -m pytest` version `pytest 9.2.0` (plugins: `anyio-4.10.0`, `cov-4.1.0`, `xdist-3.8.0`, `xonsh-0.22.7`).
  - Required libraries verified present: `PySide6` (Qt 6.8.x), `psutil` (7.2.2), `pywin32` (`win32api`, `win32con`, `win32gui`), `Pillow` (PIL).
- Environment configuration:
  - `c:\Users\KickA\Final Zero\pytest.ini`:
    ```ini
    [pytest]
    testpaths = tests
    norecursedirs = legacy .venv build dist .snapshots
    ```
  - `c:\Users\KickA\Final Zero\requirements.txt`:
    ```
    flask>=3.1.3, flask-socketio>=5.6.1, schedule>=1.2.2, psutil>=7.2.2, pyyaml>=6.0.3,
    filelock>=3.19,<4, send2trash>=2.1.0, pytest, pillow, PySide6>=6.8,<7, pywin32>=311
    ```

### 1.2 Unit Test Runner (`tests/test_monitor_*.py`)
- Test module inventory: Exactly 28 `test_monitor_*.py` files located in `c:\Users\KickA\Final Zero\tests`:
  1. `test_monitor_acceptance_guard.py` (4 tests)
  2. `test_monitor_artwork.py` (2 tests)
  3. `test_monitor_backend.py` (16 tests)
  4. `test_monitor_cli_refusals.py` (22 tests)
  5. `test_monitor_dumps.py` (19 tests)
  6. `test_monitor_handles.py` (30 tests)
  7. `test_monitor_integrity.py` (2 tests)
  8. `test_monitor_native_counters.py` (3 tests)
  9. `test_monitor_performance_ui.py` (6 tests)
  10. `test_monitor_performance.py` (33 tests)
  11. `test_monitor_process_lifecycle.py` (11 tests)
  12. `test_monitor_process_model.py` (46 tests)
  13. `test_monitor_process_tools.py` (33 tests)
  14. `test_monitor_qa_lifecycle.py` (1 test)
  15. `test_monitor_runtime_gate.py` (5 tests)
  16. `test_monitor_runtime_resources.py` (18 tests)
  17. `test_monitor_sensors.py` (15 tests)
  18. `test_monitor_session_journal.py` (12 tests)
  19. `test_monitor_system_panel.py` (17 tests)
  20. `test_monitor_system_tools.py` (37 tests)
  21. `test_monitor_tray_rendering.py` (12 tests)
  22. `test_monitor_tray.py` (34 tests)
  23. `test_monitor_updates.py` (11 tests)
  24. `test_monitor_visuals.py` (4 tests)
  25. `test_monitor_window.py` (26 tests)
  26. `test_monitor_windows_cpu.py` (17 tests)
  27. `test_monitor_windows_io.py` (26 tests)
  28. `test_monitor_windows_processes.py` (22 tests)
  - Total collected items: 488 tests.
- Execution command:
  ```powershell
  Set-Location "c:\Users\KickA\Final Zero"
  & "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q
  ```
- Execution outcome observed:
  - Result: `487 passed, 1 skipped in 31.47s`
  - Exit code: `0`
  - Regressions / Failures: `0`
- Skip diagnosis:
  - Exact node: `tests\test_monitor_session_journal.py:65: Windows session notifications unavailable (WinError 87).`
  - Source lines (`tests/test_monitor_session_journal.py:59-66`):
    ```python
    def test_real_native_session_subscription_without_changing_host_session(app):
        parent = QWidget()
        owner = QWidget(parent)
        sink = SessionEventSink(owner)
        try:
            if not sink.start():
                pytest.skip(sink.error)
    ```
    In headless/non-interactive test runners, `WTSRegisterSessionNotification` returns `WinError 87`, which the test framework handles gracefully via explicit conditional skip.
- Test fixtures and dependency harness:
  - `tests/conftest.py`: Registers marker `build` and automatically skips build-only tests unless `-m build` is supplied.
  - Qt fixtures: `app()` fixture (`QApplication.instance() or QApplication([])`) module-scoped; UI components run headless via `QT_QPA_PLATFORM=offscreen`.
  - Native NT isolation: Tests exercise native `ctypes` bindings (`ntdll`, `user32`, `kernel32`, `iphlpapi`, `wtsapi32`) with strict bounded buffer checks, memory unmapping, and zero host mutation.

---

### 1.3 Packaged Smoke Check Runner (`scripts/verify_monitor_smoke.ps1`)
- Binary Under Test: `dist\ShadowState\ShadowState.exe` (Size: 4,497,044 bytes, SHA-256: `11081130045a88f181786b8c9b77937c80c8a2f499bfb5bfb768241f9d1c5f6f`).
- Runner script: `c:\Users\KickA\Final Zero\scripts\verify_monitor_smoke.ps1`.
- Invariant contract: `c:\Users\KickA\Final Zero\scripts\monitor_smoke_contract.ps1` (`Assert-MonitorSmokeReport`).
- Execution command tested:
  ```powershell
  powershell -File "c:\Users\KickA\Final Zero\scripts\verify_monitor_smoke.ps1" -Executable "c:\Users\KickA\Final Zero\dist\ShadowState\ShadowState.exe"
  ```
- Execution outcome observed:
  - Output: `Packaged Monitor passed all 61 checks: C:\Users\KickA\Final Zero\build\monitor\packaged-smoke-<guid>.json`
  - Exit code: `0`
  - Duration: `10.19s`
  - Checks: `61 checks passed, 0 failed`
  - Screenshots generated: `<report>.png` (main window), `<report>-performance.png` (performance tab).
- Internal mechanism (`foundry_monitor/app.py` & `foundry_monitor/qa.py`):
  1. CLI handling (`app.py:89-110`): `--smoke-test <REPORT_PATH>` isolates `%LOCALAPPDATA%` into `tempfile.mkdtemp(prefix='foundry-monitor-smoke-')` to preserve user profile integrity.
  2. Sets `app.setQuitOnLastWindowClosed(False)`.
  3. Launches `MonitorAcceptance(app, window, args.smoke_test, isolated)` from `foundry_monitor/qa.py`.
  4. Exercises 61 assertions across:
     - GUI Heartbeat (297+ ticks, max gap < 140ms)
     - Virtual process model & Signal Teal/Fault Ember activity colors
     - Process navigation and activity filter resetting
     - 6 custom tray preference roundtrips and per-device tray source roundtrip
     - Full-workspace tray pause / main resume synchronization
     - 11 system workstations + 2 extra tabs wired
     - Inert child process (`--acceptance-child`) spawning: inspection, native threads/modules/maps, priority lowering, core affinity mask, suspend/resume, SHA-256 Authenticode trust verification, termination, durable `actions.jsonl` audit logging (14 events)
     - Standalone process sampler & CSV recorder
     - Isolated handle acceptance fixture (11 checks)
     - Cached offline Windows Update check
     - 11 system adapter views (`services`, `drivers`, `connections`, `adapters`, `sessions`, `users`, `autoruns`, `journal`, `system`, `updates`, `windows`)
     - Native screenshot captures (`window.grab().save(...)`)

---

### 1.4 Profile Migration Test Runner (`tests/test_monitor_profile_migration.py`)
- Target module: `foundry_monitor/profile.py` (Milestone 1 planned feature).
- Specifications observed in `PROJECT.md` (lines 85-93) and `sub_orch_m1/SCOPE.md`:
  - Functions: `profile_dir() -> Path`, `ensure_migrated(base_dir: Optional[Path] = None) -> Tuple[bool, Optional[Path]]`, `preference_path()`, `action_journal_path()`, `session_journal_path()`.
- Test suite requirements observed in `sub_orch_m1/SCOPE.md` and `teamwork_explorer_m1_3/DISPATCH.md`:
  - 6 Scenarios to test:
    1. **Clean Install (Scenario M1)**: No legacy directory `%LOCALAPPDATA%/FoundryMonitor`. Modern directory `%LOCALAPPDATA%/ShadowState` is created. `ensure_migrated()` returns `(False, None)`. Default preferences loaded.
    2. **Standard Upgrade Migration (Scenario M2)**: Legacy `%LOCALAPPDATA%/FoundryMonitor` exists with `preferences.json`, `actions.jsonl`, `session-events.jsonl`. Non-destructive copy to `%LOCALAPPDATA%/ShadowState`, pre/post SHA-256 verified, `migration_receipt.txt` created, legacy directory untouched. Returns `(True, receipt_path)`.
    3. **Idempotency (Scenario M3)**: Calling `ensure_migrated()` again when `migration_receipt.txt` exists returns `(False, receipt_path)` immediately without disk writes or re-copying.
    4. **Non-Destructive Merge (Scenario M4)**: Modern `%LOCALAPPDATA%/ShadowState` already has newer files; migration does NOT overwrite destination files.
    5. **Symlink / Junction Rejection (Scenario M5)**: If legacy directory or any internal item is a symlink or directory junction, migration aborts without traversal to prevent hijacking.
    6. **Corrupted Recovery (Scenario M6)**: If copy fails or SHA-256 verification fails mid-migration, temp files are cleaned up, no partial receipt is written, and retry is possible.
- Test runner command when implemented:
  ```powershell
  Set-Location "c:\Users\KickA\Final Zero"
  & "C:\Python313\python.exe" -m pytest tests/test_monitor_profile_migration.py -v
  ```
  Expected collected: ~6-10 tests; combined monitor suite count will rise from 488 to ~494-498 tests.

---

### 1.5 Additional Validation Scripts in `scripts/`
1. **Packaging Integrity Verifier (`scripts/verify_monitor_package.py`)**:
   - Inspects `PYZ.pyz` in standalone executable using `PyInstaller.archive.readers.CArchiveReader`.
   - Verifies bytecode equivalence between source `.py` and bundled `.pyc` for `foundry_monitor.*` and `final_zero.*`.
   - Verifies runtime DLLs (`Qt6Core.dll`, `Qt6Gui.dll`, `Qt6Widgets.dll`, `qwindows.dll`).
   - Verifies shipped assets in `_internal/assets`.
   - Verifies PE VersionInfo resources.
   - *Note on branding:* Currently line 78 hardcodes `ProductName: 'Foundry Monitor'` and default executable `dist/FoundryMonitor/FoundryMonitor.exe`. Under Milestone 3, this script must be updated/parameterized to verify `dist/ShadowState/ShadowState.exe` with `ProductName: 'Shadow State'` and `Publisher: 'The Proof Foundry'`.
2. **Icon & Brand Asset Generator (`scripts/generate_shadow_state_icons.py`)**:
   - Generates multi-res Windows icon containers (`assets/brand/shadow-state-icon.ico`, `assets/brand/shadow-state-tray.ico`) and PNG sizes (16, 20, 24, 32, 40, 48, 64, 256) from source asset `extracted_0_512x512.png`.
   - Verified command: `& "C:\Python313\python.exe" scripts/generate_shadow_state_icons.py`.
   - Result: `Shadow State icon suite verified across all sizes.` (Exit code 0).
3. **Runtime Performance Soak Gate (`scripts/runtime_performance_gate.py`)**:
   - Executes isolated Qt event loop telemetry measuring jitter, heartbeat gap, idle CPU, and RSS memory growth.
   - Command: `& "C:\Python313\python.exe" scripts/runtime_performance_gate.py --output build/runtime-review --soak-seconds 30 --offscreen`.
4. **Visual & UI Probes**:
   - `scripts/monitor_activity_visual_gate.py`: Captures native activity UI layout.
   - `scripts/monitor_diagnostics_visual_gate.py`: Captures Qt diagnostics layout.
   - `scripts/monitor_sensor_visual_gate.py`: Captures sensors and tray source selection.
   - `scripts/monitor_tray_visual_gate.py`: Exact-pixel tray contact sheets.
   - `scripts/monitor_tray_profile.py`: Measures tray rendering latency.
   - `scripts/monitor_process_view_probe.py`: Native process-view paint/role counts.
5. **Windows Sandbox Acceptance (`scripts/start_windows_install_acceptance.ps1`)**:
   - Spawns an isolated Windows Sandbox VM via `C:\Windows\System32\WindowsSandbox.exe`.
   - Executes `scripts/windows_install_acceptance.ps1` and `scripts/windows_standard_user_acceptance.ps1` inside the sandbox.
   - Mounts setup installer, installs silently, validates registry keys, uninstaller, and runs `monitor_smoke_contract.ps1` against the installed app without host mutation.

---

## 2. Logic Chain

1. **Environment Determination**:
   - Running tests using `c:\Users\KickA\Final Zero\.venv` failed (`No module named pytest`).
   - Checking system Python paths via `where.exe` revealed `C:\Python313\python.exe` (v3.13.2) with `pytest` (v9.2.0) and full PySide6 / pywin32 bindings.
   - Therefore, all test runner invocations must target `C:\Python313\python.exe` (or activate an environment with matching dependencies).

2. **Unit Test Pass Status & Regressions**:
   - Running `pytest (Get-ChildItem tests\test_monitor_*.py)` in `C:\Python313` collected exactly 488 tests across 28 modules.
   - 487 tests passed, 1 test skipped (`test_monitor_session_journal.py:65`), 0 failed.
   - The single skipped test explicitly checks `if not sink.start(): pytest.skip(sink.error)`, which occurs when Windows session notifications (`WTSRegisterSessionNotification`) return `WinError 87` in headless/non-interactive test runs.
   - Therefore, the unit test baseline is at 100% pass rate with 0 regressions.

3. **Packaged Smoke Check Validation**:
   - The compiled standalone binary `dist\ShadowState\ShadowState.exe` embeds `--smoke-test <REPORT_PATH>`.
   - Executing `scripts/verify_monitor_smoke.ps1 -Executable dist\ShadowState\ShadowState.exe` launched the binary in hidden mode.
   - `foundry_monitor/qa.py:MonitorAcceptance` ran 61 distinct assertions and captured 2 native PNG screenshots in 10.19 seconds.
   - `scripts/monitor_smoke_contract.ps1:Assert-MonitorSmokeReport` validated all 61 assertions (`passed: true`), confirming packaged parity for `ShadowState.exe`.

4. **Profile Migration Runner Planning**:
   - Profile migration (`foundry_monitor/profile.py`) is specified in `PROJECT.md` and scoped under `sub_orch_m1`.
   - The test suite `tests/test_monitor_profile_migration.py` will test 6 core migration invariants: Clean install, Standard upgrade, Idempotency, Non-destructive merge, Symlink/junction refusal, and Corrupted recovery.
   - Once implemented, running pytest on `test_monitor_profile_migration.py` will execute cleanly alongside the 28 existing modules.

5. **Packaging Script Parity Discovery**:
   - `scripts/verify_monitor_package.py` currently hardcodes defaults for `FoundryMonitor.exe` and `ProductName: 'Foundry Monitor'`.
   - For Milestone 3 packaging qualification of Shadow State, this script must be parameterized or updated to check `dist/ShadowState/ShadowState.exe` with `ProductName: 'Shadow State'` and `Publisher: 'The Proof Foundry'`.

---

## 3. Caveats

1. **Virtualenv vs System Python**: The repository-level `.venv` is Python 3.15.0a8 and is unpopulated with test packages; tests rely on `C:\Python313\python.exe`. Any CI or automated agent runner must use `C:\Python313\python.exe` or set `PATH` accordingly.
2. **Session Journal Notification Skip**: One unit test (`test_real_native_session_subscription_without_changing_host_session`) skips in non-interactive sessions due to `WinError 87`. This is an expected and designed behavior of the test harness on headless/service sessions.
3. **PowerShell Wildcard Expansion**: In PowerShell, passing `pytest tests/test_monitor_*.py` directly passes the literal wildcard string unless expanded via `(Get-ChildItem tests\test_monitor_*.py)` or invoked via a python wrapper script.
4. **Governance HOLD**: Local execution only; code signing and git push remain strictly on HOLD per Proof Foundry governance.

---

## 4. Conclusion

The Shadow State test runner and verification environment is operational, reproducible, and healthy:
1. **Unit Test Suite**: 28 modules, 488 tests collected, 487 passed, 1 gracefully skipped, 0 failures, duration 31.47s via `C:\Python313\python.exe -m pytest (Get-ChildItem tests\test_monitor_*.py)`.
2. **Packaged Smoke Suite**: Standalone binary `dist\ShadowState\ShadowState.exe` passes 61/61 smoke assertions in 10.19s via `scripts/verify_monitor_smoke.ps1 -Executable dist\ShadowState\ShadowState.exe`.
3. **Profile Migration Test Runner**: Fully scoped across 6 migration scenarios (M1-M6) and ready for execution once `foundry_monitor/profile.py` and `tests/test_monitor_profile_migration.py` are authored.
4. **Validation Scripts**: `generate_shadow_state_icons.py` verified; `verify_monitor_package.py` identified as needing Shadow State parameterization in Milestone 3; sandbox acceptance scripts ready for clean OS verification.

---

## 5. Verification Method

To independently reproduce and verify this investigation:

1. **Verify Python Environment**:
   ```powershell
   & "C:\Python313\python.exe" -c "import PySide6, psutil, win32api, PIL, pytest; print('Environment OK!')"
   ```
   *Expected:* Prints `Environment OK!` with exit code 0.

2. **Run Unit Test Suite (488 tests across 28 modules)**:
   ```powershell
   Set-Location "c:\Users\KickA\Final Zero"
   & "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q
   ```
   *Expected:* `487 passed, 1 skipped in ~31s` (Exit code 0).

3. **Run Packaged Smoke Check Suite (61 assertions against ShadowState.exe)**:
   ```powershell
   Set-Location "c:\Users\KickA\Final Zero"
   powershell -File "scripts\verify_monitor_smoke.ps1" -Executable "dist\ShadowState\ShadowState.exe"
   ```
   *Expected:* `Packaged Monitor passed all 61 checks: ...` (Exit code 0).

4. **Verify Brand Assets Generator**:
   ```powershell
   & "C:\Python313\python.exe" "scripts\generate_shadow_state_icons.py"
   ```
   *Expected:* `Shadow State icon suite verified across all sizes.` (Exit code 0).
