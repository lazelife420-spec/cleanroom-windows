## 2026-11-14T21:30:33Z

You are Worker 1 for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification.

Working Directory: c:\Users\KickA\Final Zero\foundry_monitor
State Folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_1

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

MANDATORY READING:
1. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md (Read this FIRST!)
2. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\SCOPE.md
3. c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md
4. Explorer 1 Handoff (Profile Architecture):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_1\handoff.md
5. Explorer 2 Handoff (Caller Refactoring & Backward Compatibility):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_2\handoff.md
6. Explorer 3 Handoff (Test Suite Implementation):
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_3\handoff.md

WRITE OWNERSHIP (Exclusively owned files for Milestone 1):
- `foundry_monitor/profile.py` (New module)
- `foundry_monitor/preferences.py`
- `foundry_monitor/window.py`
- `foundry_monitor/process_panel.py`
- `foundry_monitor/service_control.py`
- `foundry_monitor/session_journal.py`
- `foundry_monitor/system_panel.py`
- `tests/test_monitor_profile_migration.py` (New test file)
DO NOT MODIFY ANY OTHER CODEBASE FILES.

TASKS TO EXECUTE:
1. Implement `foundry_monitor/profile.py` following the architectural specification in Explorer 1's handoff:
   - Provide `profile_dir()`, `ensure_migrated(base_dir=None)`, `preference_path()`, `action_journal_path()`, `session_journal_path()`.
   - Implement pre-flight symlink and directory junction detection (`Path.is_symlink()`, `is_junction()`, `os.path.isjunction()`) that aborts with `ValueError` on traversal without following links.
   - Implement atomic copy staging with `tempfile.mkstemp`, `shutil.copyfile`, `shutil.copystat`, `os.fsync`, and pre/post copy SHA-256 digest comparison.
   - Implement non-destructive behavior: never overwrite existing destination files, never mutate or delete legacy files.
   - Write structured `migration_receipt.txt` recording file count, total bytes, SHA-256 hashes, and Proof Foundry publisher metadata.
   - Implement fast-path idempotency check via receipt existence and cross-process `FileLock` + in-process thread lock.
2. Refactor existing callers per Explorer 2's specifications:
   - `foundry_monitor/preferences.py`: update `preference_path()` to delegate to `profile.preference_path()`.
   - `foundry_monitor/window.py`: update `MonitorWindow.__init__` default `self.profile` to delegate to `profile.profile_dir()`. Preserve `profile_dir` override when provided.
   - `foundry_monitor/process_panel.py`: update `ProcessInspector.__init__` default `self.journal` to delegate to `profile.action_journal_path()`. Preserve `journal` override when provided.
   - `foundry_monitor/service_control.py`: update `default_journal()` to delegate to `profile.action_journal_path()`.
   - `foundry_monitor/session_journal.py`: update `SessionJournalPage.__init__` default `self.path` to delegate to `profile.session_journal_path()`. Preserve `path` override when provided.
   - `foundry_monitor/system_panel.py`: update line 300 to align default session journal path with `profile.session_journal_path()`.
3. Implement `tests/test_monitor_profile_migration.py` following Explorer 3's test suite design:
   - Cover all 6 migration scenarios (Clean Install, Standard Upgrade Migration, Idempotency fast path, Non-destructive merge, Symlink/NTFS junction rejection, Corrupted recovery with temporary file cleanup).
   - Cover helper path resolution and caller default integration tests.
4. Run builds and tests:
   - Set `$env:PYTHONPATH="C:\Users\KickA\Final Zero"`
   - Run `python -m pytest tests/test_monitor_profile_migration.py -v`
   - Run full unit test suite: `python -m pytest (Get-Item tests/test_monitor_*.py) -q`
   - Confirm all tests pass with 0 failures and 0 regressions.

REPORTING:
Write your complete handoff report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_1\handoff.md`.
Document all files created/modified, exact test commands executed, test outputs, and verification results.
When done, send a message to parent sub-orchestrator (`2feab5cd-7578-406f-bf8e-6213ddfca0f9`) with a summary and reference to your handoff.md.
