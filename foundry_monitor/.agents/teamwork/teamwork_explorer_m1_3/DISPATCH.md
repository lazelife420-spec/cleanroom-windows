## 2026-11-14T21:23:13Z
You are Explorer 3 for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification.

Working Directory: c:\Users\KickA\Final Zero\foundry_monitor
State Folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_3

MANDATORY READING:
1. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md (Read this FIRST before doing anything else!)
2. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\SCOPE.md
3. c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md

YOUR MISSION:
Design the complete test suite and verification methodology for Milestone 1 in `tests/test_monitor_profile_migration.py`.
Specifically:
1. Review existing test patterns across `tests/test_monitor_*.py` (e.g. `test_monitor_session_journal.py`, `test_monitor_window.py`, `test_monitor_preferences.py` or similar) to match testing style, conventions, pytest fixtures, and temporary directory management.
2. Formulate concrete test implementations for all 6 required migration scenarios:
   - Scenario 1: Clean Install (no legacy folder exists -> ensures modern profile initialized, no receipt created, default prefs accessible).
   - Scenario 2: Standard Upgrade Migration (legacy folder exists with preferences.json, actions.jsonl, session-events.jsonl -> verified copy, SHA-256 match, receipt created, legacy folder untouched).
   - Scenario 3: Idempotency (repeated calls to ensure_migrated do 0 additional work, receipt untouched, fast return).
   - Scenario 4: Non-Destructive Merge (if modern folder already contains a newer file, migration does NOT overwrite it).
   - Scenario 5: Symlink / Junction Rejection (if legacy folder or a file inside is a symlink or junction, migration refuses to execute and raises/aborts without traversal).
   - Scenario 6: Corrupted / Interrupted Recovery (if copy fails or file is mutated mid-copy, temp files are cleaned up, no partial receipt written, retryable).
3. Outline additional unit tests for `profile_dir()`, `preference_path()`, `action_journal_path()`, and `session_journal_path()` ensuring environment isolation (e.g. `monkeypatch.setenv('LOCALAPPDATA', ...)`).
4. Identify how to run the test suite and verify 0 regressions across the entire 488-test monitor suite.

DO NOT WRITE SOURCE CODE OR MODIFY CODEBASE FILES.
Write your findings and test strategy recommendation to `handoff.md` in your state folder (`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_3\handoff.md`).
When complete, notify parent (Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9) via send_message with a concise summary and path to your handoff.md.
