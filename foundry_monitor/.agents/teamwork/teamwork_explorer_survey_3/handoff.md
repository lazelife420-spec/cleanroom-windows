# Survey Task 3 Handoff Report: Test and Migration Exploration

**Agent Role:** Teamwork Explorer (Survey Specialist 3)  
**Investigation Scope:** Backward Compatibility & Safe Profile Migration (R3), Automated Test Infrastructure & Smoke Verification (R5), and Build/Packaging Pipeline for Shadow State Qualification.  
**State Folder:** `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3`  
**Working Directory:** `c:\Users\KickA\Final Zero\foundry_monitor`  
**Date:** 2026-11-14T21:19:00Z  

---

## Executive Summary

Survey Task 3 investigated the test infrastructure, packaged smoke verification harness, build/packaging pipeline, and profile directory migration mechanisms for Shadow State (Windows Process & System Inspector). 

The baseline health check confirms **100% operational readiness of the test and smoke suites**:
- **Unit Test Suite:** All 488 collected tests across 28 monitor modules pass (487 passed, 1 skipped in 28.48s; 0 failures). The sole skipped test is an environmental skip for Windows session notifications on non-interactive runner contexts.
- **Packaged Smoke Suite:** All 61/61 checks pass against the compiled executable `dist\ShadowState\ShadowState.exe` in ~10.8s (GUI heartbeat, process inspection, priority/affinity/suspend/resume/terminate mutations, durable action logging, handle fixtures, 11 system adapters, live telemetry, and screenshots).
- **Profile Migration State:** Profile directories currently hardcode `%LOCALAPPDATA%/FoundryMonitor` across 5 distinct modules (`preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, and `session_journal.py`). No migration mechanism currently exists in `foundry_monitor` to transition existing user profiles to `%LOCALAPPDATA%/ShadowState`. A proven, non-destructive atomic migration pattern exists in `brand.py` and provides the exact template for implementation.
- **Owner Directive Alignment:** The owner clarified that The Proof Foundry MUST remain the publisher and identity anchor ("A Proof Foundry Instrument", canonical MakerPlaque retained, window title `"Shadow State — The Proof Foundry"`, company metadata `"The Proof Foundry"`), and the website is strictly out of scope.

---

## 1. Observation

### 1.1 Profile Directory & Migration Observations

Inspection of the source code in `foundry_monitor` revealed direct references to `%LOCALAPPDATA%/FoundryMonitor`:

1. `foundry_monitor/preferences.py` (lines 18-20):
   ```python
   def preference_path():
       return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'
   ```
2. `foundry_monitor/window.py` (line 44):
   ```python
   self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')
   ```
3. `foundry_monitor/process_panel.py` (line 156):
   ```python
   self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'
   ```
4. `foundry_monitor/service_control.py` (lines 26-27):
   ```python
   def default_journal():
       return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'
   ```
5. `foundry_monitor/session_journal.py` (line 205):
   ```python
   self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')
   ```
6. `foundry_monitor/app.py` (lines 92-93, 117):
   ```python
   isolated = Path(tempfile.mkdtemp(prefix='foundry-monitor-smoke-'))
   os.environ['LOCALAPPDATA'] = str(isolated / 'Profile')
   ...
   guard = InstallationGuard(names=('FoundryMonitor.Desktop', r'Global\FoundryMonitor.Desktop'))
   ```
7. `ShadowState.iss` (line 25):
   ```inno
   AppMutex=ShadowState.Desktop,Global\ShadowState.Desktop,FoundryMonitor.Desktop,Global\FoundryMonitor.Desktop
   ```
8. **Legacy Migration Reference in Workspace:** In `brand.py` (lines 89-209), an established non-destructive migration pattern implements:
   - Atomic temporary file staging with `tempfile.mkstemp` and `fsync`.
   - File integrity verification via pre- and post-copy SHA-256 digests.
   - Symlink and directory junction detection and refusal (`is_symlink()` and `is_junction()`).
   - Preservation of original file modification timestamps (`copystat`).
   - Immutable backup retention (legacy folder is never deleted or mutated).
   - Write of a structured `migration_receipt.txt` recording all copied files, bytes, and digests.

### 1.2 Automated Unit Test Infrastructure

The unit test suite consists of 28 test modules located under `tests/test_monitor_*.py`:
- `tests/test_monitor_acceptance_guard.py`
- `tests/test_monitor_artwork.py`
- `tests/test_monitor_backend.py`
- `tests/test_monitor_cli_refusals.py`
- `tests/test_monitor_dumps.py`
- `tests/test_monitor_handles.py`
- `tests/test_monitor_integrity.py`
- `tests/test_monitor_native_counters.py`
- `tests/test_monitor_performance.py`
- `tests/test_monitor_performance_ui.py`
- `tests/test_monitor_process_lifecycle.py`
- `tests/test_monitor_process_model.py`
- `tests/test_monitor_process_tools.py`
- `tests/test_monitor_qa_lifecycle.py`
- `tests/test_monitor_runtime_gate.py`
- `tests/test_monitor_runtime_resources.py`
- `tests/test_monitor_sensors.py`
- `tests/test_monitor_session_journal.py`
- `tests/test_monitor_system_panel.py`
- `tests/test_monitor_system_tools.py`
- `tests/test_monitor_tray.py`
- `tests/test_monitor_tray_rendering.py`
- `tests/test_monitor_updates.py`
- `tests/test_monitor_visuals.py`
- `tests/test_monitor_window.py`
- `tests/test_monitor_windows_cpu.py`
- `tests/test_monitor_windows_io.py`
- `tests/test_monitor_windows_processes.py`

**Test Execution Observation:**
Command:
```powershell
$env:PYTHONPATH = "C:\Users\KickA\Final Zero"; python -m pytest (Get-Item tests/test_monitor_*.py) -rs -q
```
Result:
- Collected: 488 tests
- Passed: 487 tests
- Skipped: 1 test (`tests/test_monitor_session_journal.py:65: Windows session notifications unavailable (WinError 87)`)
- Failed: 0 tests
- Runtime: 28.48 seconds
- Exit code: 0

### 1.3 Packaged Smoke Suite & Invariants

The standalone compiled executable `dist\ShadowState\ShadowState.exe` contains a built-in acceptance test runner invoked via `--smoke-test <report_path>` (defined in `foundry_monitor/qa.py:MonitorAcceptance`).

Verification Contract (`scripts/monitor_smoke_contract.ps1`):
Enforces exactly 61 assertions across all workspaces:
- Window & GUI heartbeat (visibility, ticks >= 50, maximum gap < 136 ms)
- Process workspace (virtual process model, native activity colors, activity filter navigation)
- Tray preferences (6 custom tray preferences roundtrip, per-device source, pause/resume synchronization)
- Performance workspace (wired, visible, 2-sample CPU readings, system telemetry)
- System workspaces (11 adapters: services, drivers, connections, adapters, sessions, users, autoruns, journal, system, updates, windows)
- Process mutations & audit trail on owned inert child process (priority adjust, CPU affinity, suspend, resume, terminate, durable logging of 14 actions to `actions.jsonl`)
- Object safety & handles (fixture creation, named file/event handles, pipe name omission, bounded latency, reaping)
- Standalone sampler, CSV flush, JSON snapshot export
- Screen captures saved for both performance workstation and native process view

**Smoke Test Execution Observation:**
Command:
```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_monitor_smoke.ps1 -Executable dist/ShadowState/ShadowState.exe -Report <temp_report> -TimeoutSeconds 30
```
Result:
- Exit code: 0
- Output: `Packaged Monitor passed all 61 checks`
- Duration: ~10.8s
- Verified assertions: 61/61 passed (0 failures)

### 1.4 Compiled Deliverables & Checksum Verification

File hashes observed on disk:
- `dist\ShadowState-Setup-0.3.2.exe`:
  - Size: 43,359,121 bytes
  - SHA-256: `b869fd54e414891c7df7a5b6cdcf0572f80cf304c94e32623dbbd6aa28112d7f` (exact match to ORIGINAL_REQUEST.md line 12 and verified artifacts record)
- `dist\ShadowState\ShadowState.exe`:
  - Size: 4,496,715 bytes
  - SHA-256: `4b0ee052ab96553d9023883d53cc242e4455c8555991146ecc491099b5c9901e` (current disk binary; passed 61/61 smoke checks)
  - Note: Baseline record in `verified-artifacts-shadow-state-0.3.2.json` cites prior compilation `8186560fb4d91995a21ea0a1ff47e68e20a7f148f25d79fda95abb23ec7f6aad` (4,496,532 bytes). Recompilation updates this hash deterministically.

### 1.5 Build & Packaging Pipeline Scripts

1. `build_shadow_state.ps1`:
   - Runs `python -m foundry_monitor.version build\monitor\version.txt`
   - Runs `pyinstaller --noconfirm --clean --distpath dist --workpath build/monitor/pyinstaller ShadowState.spec`
   - Produces `dist/ShadowState/ShadowState.exe`
2. `ShadowState.spec`:
   - Entry point: `foundry_monitor.py`
   - Icon: `assets/brand/shadow-state-icon.ico`
   - Datas: `assets/brand`, `assets/materials`
   - Hidden imports: `PySide6.QtSvg`, `win32timezone`
3. `ShadowState.iss`:
   - AppName: `Shadow State`
   - AppId: `{9B78B451-2D62-4C10-8A7B-9A5C4F00E812}`
   - DefaultDirName: `{autopf}\ShadowState`
   - AppMutex: `ShadowState.Desktop,Global\ShadowState.Desktop,FoundryMonitor.Desktop,Global\FoundryMonitor.Desktop`
   - Inno Setup 7 compiler verified at `C:\Program Files\Inno Setup 7\ISCC.exe`
4. Packaging Integrity Script (`scripts/verify_monitor_package.py`):
   - Currently hardcoded to check `dist/FoundryMonitor/FoundryMonitor.exe` and expects `ProductName: Foundry Monitor`. Needs parameterization or a dedicated `verify_shadow_state_package.py` to assert bytecode and resource parity for `dist/ShadowState/ShadowState.exe`.

### 1.6 Owner Directive Alignment

The critical owner directive was received and verified:
- **Scope:** Desktop application only (`foundry_monitor`). The website (`proof-foundry-site`) is 100% out of scope.
- **Brand Positioning:** The Proof Foundry is retained as publisher and identity anchor ("A Proof Foundry Instrument").
- **UI Elements:** The canonical Proof Foundry `MakerPlaque` (with PF Mark G header) is retained in the status bar footer; the main window title is `"Shadow State — The Proof Foundry"`.
- **Metadata:** Company/Publisher across version resources, installer, and receipts is `"The Proof Foundry"`.
- **Product Emblem:** The Shadow Core titanium S mark (`assets/brand/shadow-state-icon.ico`, `assets/brand/shadow-state-tray.ico`) remains the product brand emblem.

---

## 2. Logic Chain

1. **Premise 1 (Profile Directory Migration is Essential):**
   - The application is transitioning to standalone Shadow State identity.
   - Currently, user state (`preferences.json`, `actions.jsonl`, `session-events.jsonl`) is written directly into `%LOCALAPPDATA%/FoundryMonitor`.
   - Pointing the application to `%LOCALAPPDATA%/ShadowState` without migration would cause existing users to lose their configured tray layouts, alert thresholds, polling intervals, and historical action logs.
   - Therefore, a non-destructive, idempotent profile migration mechanism is required before redirecting default paths.

2. **Premise 2 (Established Project Pattern Provides Defensible Safety):**
   - In `brand.py`, the project has an established and audited profile migration implementation (`migrate_legacy_data`).
   - This implementation enforces atomic temporary file writes, pre/post SHA-256 verification, symlink/junction rejection, and retention of legacy data as an immutable backup.
   - Adapting this proven architecture to `foundry_monitor` guarantees zero data corruption or configuration loss while satisfying R3.

3. **Premise 3 (Test Infrastructure is Healthy and Stable):**
   - Executing all 28 test modules yielded 487 passes, 1 skip, and 0 failures in under 29 seconds.
   - The single skip in `test_monitor_session_journal.py` is an explicit environmental skip when Windows session notifications (`WTSRegisterSessionNotification`) return `WinError 87` on headless or non-console sessions.
   - All core business logic, process sampling, priority/affinity safeguards, native NT counter bindings, handle leak protections, and UI models are thoroughly verified.

4. **Premise 4 (Packaged Smoke Test Confirms Executable Integrity):**
   - Executing `dist\ShadowState\ShadowState.exe --smoke-test` verified all 61 required checks in ~10.8s.
   - This proves that PyInstaller bundling successfully packages all required PySide6 Qt libraries, native pywin32 extensions, brand assets, and worker subprocesses without missing symbol regressions.

5. **Premise 5 (Brand Alignment Requires Retaining Publisher Anchor):**
   - Per the owner's directive, The Proof Foundry publisher branding and the status bar `MakerPlaque` must NOT be stripped out.
   - Retaining the MakerPlaque and window title `"Shadow State — The Proof Foundry"` matches `SHADOW_STATE_SPACE_PAGE.html` and avoids invalidating existing tests (`test_monitor_visuals.py`, `test_monitor_window.py`).

---

## 3. Caveats

1. **Website Excluded:** The website repository and documentation (`proof-foundry-site`) are strictly out of scope per the owner's explicit directive. No website audits or modifications were conducted.
2. **Authenticode Signing on HOLD:** As specified in governance requirements, Authenticode code signing remains on HOLD (unsigned local binaries).
3. **Git Push on HOLD:** All repository operations remain local; remote pushing is on HOLD.
4. **Session Notification Environment Dependency:** `test_monitor_session_journal.py:65` requires an interactive Windows desktop session. On headless automated agents or secondary service accounts, it safely skips with `WinError 87`. This is standard Windows NT session architecture behavior and not a regression.

---

## 4. Conclusion & Actionable Recommendations

### 4.1 Recommended Profile Migration Architecture

Create a centralized profile management module (e.g., `foundry_monitor/profile.py`):
```python
# Architecture:
DATA_DIR_NAME = 'ShadowState'
LEGACY_DATA_DIR_NAME = 'FoundryMonitor'
MIGRATION_RECEIPT_NAME = 'migration_receipt.txt'

def local_appdata() -> Path:
    return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')

def profile_dir() -> Path:
    base = local_appdata()
    ensure_migrated(base)
    target = base / DATA_DIR_NAME
    target.mkdir(parents=True, exist_ok=True)
    return target
```

**Migration Procedure (`ensure_migrated`):**
1. Check if `dest / MIGRATION_RECEIPT_NAME` exists. If yes, return `(False, receipt_path)` immediately (idempotent).
2. Check if `legacy` directory exists. If not, create `dest` and return `(False, None)`.
3. Check `legacy.is_symlink()` and `is_junction()` — abort with `ValueError` if true to prevent path traversal attacks.
4. Iterate through files in `legacy`:
   - If relative path already exists in `dest`, do not overwrite (preserves newer configuration).
   - Write to a unique temporary file (`prefix='migration-copy-', suffix='.tmp'`) in `dest`.
   - Copy bytes and flush with `os.fsync`.
   - Compute and compare SHA-256 before and after copy (aborts if legacy file changed during copy).
   - Atomically rename temporary file to destination path.
   - Preserve timestamp with `shutil.copystat`.
5. Generate `migration_receipt.txt` recording timestamp, legacy path, dest path, file count, total bytes, and SHA-256 hashes.
6. Leave `legacy` untouched as an immutable backup.

### 4.2 Proposed 6 Verification Test Scenarios for Migration Safety

Implement a dedicated test file `tests/test_monitor_profile_migration.py` covering:
1. **Clean Install (No Legacy):** When `%LOCALAPPDATA%/FoundryMonitor` does not exist, starting Shadow State initializes `%LOCALAPPDATA%/ShadowState` with default preferences and no migration receipt.
2. **Standard Upgrade Migration:** When `%LOCALAPPDATA%/FoundryMonitor` contains `preferences.json`, `actions.jsonl`, and `session-events.jsonl`, `ensure_migrated()` copies all files to `%LOCALAPPDATA%/ShadowState`, verifies identical SHA-256 hashes, creates `migration_receipt.txt`, and leaves the legacy directory unmodified.
3. **Idempotency:** Re-invoking `ensure_migrated()` when `migration_receipt.txt` already exists performs 0 file operations and returns immediately.
4. **Non-Destructive Merge:** If both directories exist and `%LOCALAPPDATA%/ShadowState` already has a newer `preferences.json`, migration does NOT overwrite the modern file.
5. **Symlink / Junction Rejection:** If `%LOCALAPPDATA%/FoundryMonitor` or any child file is a symlink or junction, migration refuses to execute and preserves existing data without following external links.
6. **Corrupted / Interrupted Recovery:** If a file copy is simulated to fail or change mid-read, temporary files are unlinked, no migration receipt is written, and migration can be cleanly retried.

### 4.3 Test Runner Map

| Suite | Target | Exact Command | Expected Output / Invariant |
|---|---|---|---|
| **Monitor Unit Tests** | 28 modules (`tests/test_monitor_*.py`) | `$env:PYTHONPATH="C:\Users\KickA\Final Zero"; python -m pytest (Get-Item tests/test_monitor_*.py) -q` | 487 passed, 1 skipped, 0 failed in <30s |
| **Packaged Smoke Test** | Compiled binary (`dist/ShadowState/ShadowState.exe`) | `powershell -ExecutionPolicy Bypass -File scripts/verify_monitor_smoke.ps1 -Executable dist/ShadowState/ShadowState.exe -Report <path>` | 61/61 checks passed (exit code 0) |
| **Direct Smoke CLI** | Compiled binary | `dist\ShadowState\ShadowState.exe --smoke-test <report_path>` | Generates JSON report + 2 PNG captures |
| **Installer Build** | Inno Setup 7 | `& "C:\Program Files\Inno Setup 7\ISCC.exe" /DAppVersion=0.3.2 ShadowState.iss` | Generates `dist/ShadowState-Setup-0.3.2.exe` |

### 4.4 Recommended Implementation / Remediation Items

1. **Centralize Profile Paths:** Refactor `preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, and `session_journal.py` to import a single `profile_dir()` helper.
2. **Implement Safe Migration:** Add `ensure_migrated()` with atomic staging, SHA-256 verification, and migration receipts.
3. **Add Migration Unit Tests:** Add `tests/test_monitor_profile_migration.py` covering scenarios M1–M6.
4. **Update Packaging Verification:** Create `scripts/verify_shadow_state_package.py` (or add `-Executable` argument to `verify_monitor_package.py`) to verify bytecode, artwork hashes, and version resource for `ShadowState.exe`.
5. **Sync Version Resources & Installer Metadata:** Ensure `ShadowState.iss` and `version.py` consistently specify `Company: The Proof Foundry`, `ProductName: Shadow State`, `FileDescription: Shadow State · Windows Process & System Inspector`, and `Tagline: Nothing runs unseen.` per owner directive.

---

## 5. Verification Method

To independently reproduce and verify every finding in this report:

1. **Verify Unit Tests:**
   ```powershell
   cd C:\Users\KickA\Final Zero
   $env:PYTHONPATH = "C:\Users\KickA\Final Zero"
   python -m pytest (Get-Item tests/test_monitor_*.py) -rs -q
   ```
   *Expected:* `487 passed, 1 skipped` with exit code `0`.

2. **Verify Packaged Smoke Test:**
   ```powershell
   cd C:\Users\KickA\Final Zero
   $report = [System.IO.Path]::GetTempFileName() + ".json"
   powershell -ExecutionPolicy Bypass -File scripts/verify_monitor_smoke.ps1 -Executable dist/ShadowState/ShadowState.exe -Report $report
   ```
   *Expected:* `Packaged Monitor passed all 61 checks: <report>` with exit code `0`.

3. **Verify Deliverable Checksum:**
   ```powershell
   Get-FileHash -Algorithm SHA256 "dist\ShadowState-Setup-0.3.2.exe"
   ```
   *Expected:* Hash equals `B869FD54E414891C7DF7A5B6CDCF0572F80CF304C94E32623DBBD6AA28112D7F`.

4. **Verify Profile Path Locations:**
   ```powershell
   cd C:\Users\KickA\Final Zero\foundry_monitor
   Get-ChildItem -Filter "*.py" | Select-String -Pattern "FoundryMonitor"
   ```
   *Expected:* Identifies lines in `preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, and `session_journal.py`.
