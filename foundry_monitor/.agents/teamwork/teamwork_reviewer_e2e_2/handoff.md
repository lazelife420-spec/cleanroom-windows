# Reviewer 2 Handoff Report: Shadow State E2E Testing Track

**Date**: 2026-11-14T21:45:00Z  
**Author**: Reviewer 2 (`teamwork_reviewer_e2e_2`)  
**Roles**: Reviewer, Adversarial Critic  
**Review Target**: `TEST_INFRA.md`, `TEST_READY.md`, Brand Governance, Profile Migration (M1-M6), Quality Gates 1-4  
**Verdict**: **REQUEST_CHANGES**

---

## 1. Review & Challenge Summary

| Dimension | Assessment | Status |
|---|---|---|
| **Gate 1: Unit & Integration Pass** | 501 passed, 1 skipped across 29 modules | **PASS** |
| **Gate 2: Packaged Smoke Pass** | 61/61 assertions passed against standalone binary | **PASS** |
| **Gate 3: Profile Migration Pass** | 14/14 tests passed in `test_monitor_profile_migration.py` | **PASS** (Tests pass, but documented claim was premature) |
| **Gate 4: Packaging Verification** | `verify_monitor_package.py` crashes on bytecode & expects legacy strings | **FAIL (BLOCKING)** |
| **Brand Governance Enforcement** | Runtime code conforms, but automated test suite has 0 assertions | **NEEDS ENFORCEMENT** |
| **Security Boundaries** | Local only respected; junction vulnerability in `profile.py` `dest` | **NEEDS REMEDIATION** |

---

## 2. Observation

### Observation 1: Gate 4 Execution Failure (Packaging Parity Breakage)
- Command executed:
  ```powershell
  Set-Location "c:\Users\KickA\Final Zero"
  & "C:\Python313\python.exe" scripts/verify_monitor_package.py --executable dist/ShadowState/ShadowState.exe
  ```
- Verbatim tool output:
  ```
  RuntimeError: Packaged module does not match current source: foundry_monitor.preferences
  ```
  Exit code: `1`.
- Source file inspection (`scripts/verify_monitor_package.py:78-82`):
  ```python
  for key, expected in {'ProductName': 'Foundry Monitor', 'FileDescription': 'Foundry Monitor',
                        'ProductVersion': VERSION + '.0', 'FileVersion': VERSION + '.0',
                        'OriginalFilename': 'FoundryMonitor.exe'}.items():
      if values.get(key) != expected:
          raise RuntimeError(f'Windows version resource differs: {key}')
  ```
  The packaging verifier asserts legacy `Foundry Monitor` string resources rather than the specified `Shadow State` and `The Proof Foundry` resources. Furthermore, the standalone executable was compiled prior to the M1 profile migration refactoring in `foundry_monitor/preferences.py`, causing bytecode divergence.

### Observation 2: Brand Governance Test Coverage Void
- Search across all test suites:
  ```powershell
  Select-String -Path '..\tests\test_monitor_*.py' -Pattern 'The Proof Foundry', 'MakerPlaque', 'Shadow State — The Proof Foundry'
  ```
  Results: Exactly 2 matches across 29 test files (`test_monitor_process_model.py:364` and `test_monitor_profile_migration.py:134`).
- Inspection of `tests/test_monitor_window.py`: Zero assertions check `window.windowTitle()` or the presence of `MakerPlaque`.
- Inspection of `qa.py` (which powers the 61 packaged smoke checks): Zero assertions check `windowTitle` or `MakerPlaque`.
- Runtime verification via Python Qt probe:
  ```
  TITLE: Shadow State — The Proof Foundry
  CHILDREN: ['', '', 'makerPlaque']
  ```
  The implementation in `foundry_monitor/window.py` correctly sets `setWindowTitle('Shadow State — The Proof Foundry')` and adds `MakerPlaque(self)` to the status bar, but this critical requirement from the Owner Directive has **zero automated test regressions protecting it**.
- Document discrepancy in `TEST_READY.md:148`:
  Table 4 marks Feature 45 (`Canonical Proof Foundry MakerPlaque`) as `[x] [x] [x] [x] **QUALIFIED**`, claiming complete Tier 1-4 coverage when no automated test asserts its existence or geometry.

### Observation 3: Security Vulnerability in Profile Migration (`profile.py`)
- Inspection of `foundry_monitor/profile.py:180-200`:
  ```python
  base = Path(base_dir) if base_dir is not None else _local_appdata()
  dest = base / PROFILE_DIR_NAME
  legacy = base / LEGACY_PROFILE_DIR_NAME
  receipt = dest / MIGRATION_RECEIPT_NAME

  if receipt.exists():
      _migrated = True
      return False, receipt

  if _is_linked(legacy):
      raise ValueError(...)

  if not legacy.is_dir():
      dest.mkdir(parents=True, exist_ok=True)
      _migrated = True
      return False, None
  ```
  `profile.py` rigorously validates `legacy` and all its children against symlinks and NTFS junctions (`_is_linked()`), but **fails to validate `dest` (`%LOCALAPPDATA%/ShadowState`)**. If `dest` has been pre-created as an NTFS junction pointing to another directory, `dest.mkdir(parents=True, exist_ok=True)` succeeds and migration blindly copies legacy files into the junction target.

### Observation 4: Independent Execution of Unit and Smoke Test Suites
- Unit test suite:
  ```powershell
  $env:QT_QPA_PLATFORM = "offscreen"
  & "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q
  ```
  Result: `501 passed, 1 skipped in 31.46s` (Exit code 0).
- Packaged smoke checks:
  ```powershell
  powershell -File "scripts\verify_monitor_smoke.ps1" -Executable "dist\ShadowState\ShadowState.exe"
  ```
  Result: `Packaged Monitor passed all 61 checks: build\monitor\packaged-smoke-11555d43afc74a98a020ddda95a5e336.json` (Exit code 0).
- Gate 3 Profile Migration:
  ```powershell
  & "C:\Python313\python.exe" -m pytest tests/test_monitor_profile_migration.py -v
  ```
  Result: `14 passed in 1.11s` (Exit code 0, covering Scenarios M1-M6 and helper resolution).

### Observation 5: Document Inconsistencies Between `TEST_INFRA.md` and `TEST_READY.md`
- `TEST_READY.md` lines 15 & 40 report baseline as `488 collected (487 passed, 1 skipped)`. The suite now collects 502 tests (501 passed, 1 skipped) with the addition of `test_monitor_profile_migration.py`.
- `TEST_INFRA.md:230` reports Feature 46 as `IN PROGRESS (M1)`, whereas `TEST_READY.md:149` reports it as `QUALIFIED (M1 Scenarios M1-M6)`.
- `TEST_READY.md:181-187` declares Gate 4 as `READY FOR VALIDATION`, which fails upon invocation.

---

## 3. Logic Chain

1. From Observation 1, `scripts/verify_monitor_package.py` fails when pointed at `dist/ShadowState/ShadowState.exe` due to bytecode desynchronization with `foundry_monitor/preferences.py` and hardcoded expectation of predecessor brand strings (`Foundry Monitor`).
2. Therefore, Gate 4 (Packaging and Surface Verification) cannot pass in the current repository state and is not ready for production release. Declaring Gate 4 "READY FOR VALIDATION" in `TEST_READY.md` is inaccurate.
3. From Observation 2, the Owner Directive specifically mandated that The Proof Foundry remain publisher and identity anchor ("Shadow State — The Proof Foundry", MakerPlaque in status bar). While `window.py` implements these properties, not a single test in the 502-test unit suite or the 61-assertion smoke suite validates them.
4. Marking Feature 45 as `QUALIFIED` across all 4 tiers in `TEST_READY.md` Table 4 without automated test assertions represents self-certifying documentation without genuine independent verification.
5. From Observation 3, `foundry_monitor/profile.py` leaves `dest` unchecked for symlinks and junctions, creating an exploitable boundary flaw on multi-user Windows workstations.
6. From Observation 4, Gates 1, 2, and 3 pass functionally, but from Observations 1, 2, 3, and 5, significant gaps in packaging parity, brand test enforcement, security validation, and documentation accuracy must be remediated.
7. Consequently, the review verdict must be `REQUEST_CHANGES`.

---

## 4. Findings & Remediation Requests

### Finding 1 [CRITICAL]: Gate 4 Packaging Parity Broken
- **What**: `scripts/verify_monitor_package.py --executable dist/ShadowState/ShadowState.exe` crashes with `RuntimeError: Packaged module does not match current source: foundry_monitor.preferences`, and asserts legacy `Foundry Monitor` string metadata.
- **Where**: `scripts/verify_monitor_package.py:78-83`, `dist/ShadowState/ShadowState.exe`.
- **Why**: Standalone distribution binary has not been rebuilt against refactored source modules, and the verification script does not assert the Shadow State brand contract.
- **Remediation**:
  1. Update `scripts/verify_monitor_package.py` to assert `ProductName: 'Shadow State'`, `CompanyName: 'The Proof Foundry'`, `FileDescription: 'Shadow State: Windows Process & System Inspector'`, and `OriginalFilename: 'ShadowState.exe'`.
  2. Rebuild the standalone executable (`build_shadow_state.ps1` or PyInstaller) so bytecode matches updated sources.

### Finding 2 [MAJOR]: Zero Automated Test Enforcement for Brand Governance
- **What**: Window title (`"Shadow State — The Proof Foundry"`) and permanent `MakerPlaque` status bar widget have zero test assertions in `tests/` and zero assertions in `qa.py`.
- **Where**: `tests/test_monitor_window.py`, `foundry_monitor/qa.py`, `scripts/monitor_smoke_contract.ps1`.
- **Why**: Owner Directive marked Brand Governance as a critical priority. Without regression tests, future UI refactorings can drop the publisher anchor undetected.
- **Remediation**:
  1. Add unit tests in `tests/test_monitor_window.py` asserting:
     - `window.windowTitle() == 'Shadow State — The Proof Foundry'`
     - Status bar permanent widgets include `MakerPlaque`
     - Window minimum size enforces at least 900x580 to prevent plaque clipping
  2. Add an assertion in `qa.py` verifying the window title and plaque presence in packaged smoke checks.

### Finding 3 [MAJOR]: Unchecked Destination Junction in Profile Migration
- **What**: `ensure_migrated()` does not check if `dest` (`%LOCALAPPDATA%/ShadowState`) is a symlink or junction.
- **Where**: `foundry_monitor/profile.py:180-197`.
- **Why**: If an attacker or external process places a directory junction at `ShadowState`, migration files will be planted into the junction target.
- **Remediation**:
  Add `if _is_linked(dest): raise ValueError(...)` before creating directories or copying files in `ensure_migrated()`. Add a corresponding test scenario in `test_monitor_profile_migration.py`.

### Finding 4 [MINOR]: Documentation Inconsistencies & Outdated Counts
- **What**: `TEST_INFRA.md` and `TEST_READY.md` disagree on Feature 46 status (`IN PROGRESS` vs `QUALIFIED`), and report 488 collected tests instead of the current 502.
- **Where**: `TEST_INFRA.md:230,326`, `TEST_READY.md:15,40,149,187`.
- **Remediation**: Update test counts to 502 (501 passed, 1 skipped) and reconcile Feature 46 status.

---

## 5. Adversarial Stress-Test Challenges

### Challenge 1: Hijacked Target Profile Directory
- **Assumption Challenged**: Profile migration cannot be redirected via filesystem links.
- **Attack Scenario**: Pre-create `%LOCALAPPDATA%/ShadowState` as an NTFS junction pointing to `C:\TargetFolder`. Run Shadow State. Migration discovers legacy `%LOCALAPPDATA%/FoundryMonitor`, copies files into `C:\TargetFolder`.
- **Blast Radius**: Arbitrary file creation / directory planting.
- **Mitigation**: Reject linked `dest` with `_is_linked(dest)` prior to directory operations.

### Challenge 2: Accidental Brand Regression
- **Assumption Challenged**: Brand decoupling and publisher retention will remain intact.
- **Attack Scenario**: A developer refactors `window.py` title or replaces the status bar without noticing `MakerPlaque`. All 502 unit tests and 61 smoke checks pass cleanly without noticing the loss of the publisher anchor.
- **Blast Radius**: Complete violation of Owner Directive without CI detection.
- **Mitigation**: Codify window title and `MakerPlaque` presence into `test_monitor_window.py` and `Assert-MonitorSmokeReport`.

---

## 6. Caveats

- Code signing and remote publishing were verified as on HOLD (0 git pushes, local verification only).
- Non-interactive skips on `WTSRegisterSessionNotification` (`WinError 87`) in `test_monitor_session_journal.py` are expected in headless/CI environments and represent safe degradation.

---

## 7. Conclusion

While the core functionality of Shadow State, the 61-assertion packaged smoke runner, and the newly authored 14-test M1 profile migration suite demonstrate high engineering quality, **Gate 4 is currently broken**, and **critical Brand Governance requirements lack automated test protection**.

**Verdict**: **REQUEST_CHANGES**

---

## 8. Verification Method

To verify these findings:
1. **Gate 4 Failure**:
   ```powershell
   Set-Location "c:\Users\KickA\Final Zero"
   & "C:\Python313\python.exe" scripts/verify_monitor_package.py --executable dist/ShadowState/ShadowState.exe
   ```
   *Expected result*: `RuntimeError: Packaged module does not match current source: foundry_monitor.preferences`.
2. **Missing Brand Tests**:
   ```powershell
   Select-String -Path '..\tests\test_monitor_*.py' -Pattern 'Shadow State — The Proof Foundry'
   ```
   *Expected result*: 0 matches.
3. **Unit Tests Independent Pass**:
   ```powershell
   $env:QT_QPA_PLATFORM = "offscreen"
   & "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q
   ```
   *Expected result*: `501 passed, 1 skipped`.
4. **Smoke Checks Independent Pass**:
   ```powershell
   powershell -File "scripts\verify_monitor_smoke.ps1" -Executable "dist\ShadowState\ShadowState.exe"
   ```
   *Expected result*: `Packaged Monitor passed all 61 checks`.
