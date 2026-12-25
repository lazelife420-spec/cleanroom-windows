# Shadow State 0.3.2 Qualification Dossier

**Product Identity:** SHADOW STATE · Windows Process & System Inspector  
**Publisher:** The Proof Foundry  
**Baseline Date:** November 14, 2026  
**Artifact Index:** `build/monitor/verified-artifacts-shadow-state-0.3.2.json`  
**Status:** Local Unsigned Candidate · Packaged Smoke Passed · Release on HOLD  

---

## 1. Deliverables & Checksums

| Deliverable | Bytes | Format | SHA-256 Checksum | Authenticode |
|---|---:|---|---|---|
| `ShadowState.exe` | 4,523,220 | PE32+ x64 GUI | `6b84a2b83739cba063047606756b4e396abc817964979f96d0122299ba4a92dd` | NotSigned |
| `ShadowState-Setup-0.3.2.exe` | 43,387,975 | Inno Setup 6 | `65747711e65a9ec8ae68772f54dbe717e13b54197b35d59db57c4523f3878d73` | NotSigned |

Both binaries are local, unsigned candidates compiled on Windows 10 x64.
Both binaries embed PE VersionInfo metadata identifying publisher as **The Proof Foundry** and product as **Shadow State**.
All prior Foundry Monitor baselines remain archived and unmutated under `build/monitor/baselines`.

---

## 2. Integrated Product Architecture

1. **The Shadow Core Design System:**
   - Machined titanium S emblem integrated into header instrument beam and multi-resolution Windows icon containers (`assets/brand/shadow-state-icon.ico`, `assets/brand/shadow-state-tray.ico`).
   - Semantic color tokens: **Signal Teal** (`#40D9C7`), **Fault Ember** (`#FF694C`), **Titanium** (`#A5B4BD`), **Obsidian** (`#10161C`), and **Gunmetal** (`#38454F`).
   - Canonical **The Proof Foundry Maker Plaque** anchored at bottom right with official `PF Mark G` emblem.
2. **Operational Truth & Telemetry:**
   - Unambiguous state indicators: `LIVE`, `PAUSED`, `STALE`, `WAITING`, and `UNAVAILABLE`.
   - Automatic background polling halts when paused, suppressing animated pulses and logging the exact age of retained samples.
   - Unavailable OS counters are never rendered as zero.
3. **Target Re-validation & Safety:**
   - Destructive actions require triple-anchor validation: `(PID, create_time, executable)`.
   - Revalidates immediately before `TerminateProcess` or priority adjustments.
   - Refuses modification of Shadow State, all parent/shell ancestors, system PIDs (0–4), and Windows critical processes.
   - Tree termination re-checks hierarchy members and aborts if new processes appear.
4. **Snapshot Receipts & Privacy:**
   - JSON snapshots embed `captured_utc`, `metric_definitions`, and scope.
   - CSV exports enforce formula-injection protection (escapes leading `=`, `+`, `-`, `@`).
   - Computes reproducible SHA-256 digest reported in status bar upon file flush.
   - Optional user profile path and username redaction supported via `redact_row`.

---

## 3. Verification & Test Evidence

### 3.1 Unit Test Suite
- **Executed:** `pytest tests/test_monitor_*.py` (29 test modules including `test_monitor_profile_migration.py`)
- **Results:** 512 passed, 1 skipped in 31.80s (Exit code 0).
- **Regressions:** 0.

### 3.2 Packaged Smoke Suite (Standalone Binary)
- **Executable:** `dist/ShadowState/ShadowState.exe --smoke-test`
- **Results:** 61 checks passed in 10.816s (Exit code 0).
- **Report:** `build/monitor/shadow-state-smoke-report.json`.
- **Key Invariants Verified:**
  - GUI heartbeat: 297 ticks (maximum gap 135.94 ms).
  - Virtual process model & native activity colors.
  - Six custom tray preferences roundtrip.
  - Isolated handle fixtures, minidump helper, and cached update searches.
  - Durable action logging to `actions.jsonl`.

### 3.3 Visual & Responsive Scaling
- Native resolution: `1280 × 820` (Process and Performance workstations).
- Minimum window size: `900 × 580` verified without control truncation.
- Icon proofs verified at 16, 20, 24, 32, 48, 64, 128, and 256 px.

---

## 4. Governance & Exclusions

The following areas remain strictly on **HOLD** per Proof Foundry governance:
- Trusted Authenticode signing (requires hardware token / HSM).
- Public website release and git push to remote origin.
- Automated installation outside developer environment.
