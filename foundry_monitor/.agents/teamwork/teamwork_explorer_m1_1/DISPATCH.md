## 2026-11-14T21:22:59Z
Sender: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
Priority: MESSAGE_PRIORITY_HIGH

You are Explorer 1 for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification.

Working Directory: c:\Users\KickA\Final Zero\foundry_monitor
State Folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_1

MANDATORY READING:
1. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md (Read this FIRST before doing anything else!)
2. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\SCOPE.md
3. c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md

YOUR MISSION:
Analyze the profile migration implementation requirements for `foundry_monitor/profile.py`.
Specifically:
1. Examine `brand.py` (specifically lines 80-210) to see the existing reference implementation of safe, atomic, non-destructive migration (`migrate_legacy_data`, symlink/junction detection, SHA-256 pre/post hashing, copystat timestamp preservation, atomic temp files, receipt generation).
2. Examine `preferences.py` to see how preferences are currently resolved, loaded, and saved.
3. Formulate the precise architectural design for `foundry_monitor/profile.py`, including:
   - Function signatures: `profile_dir()`, `ensure_migrated(base_dir=None)`, `preference_path()`, `action_journal_path()`, `session_journal_path()`.
   - Windows path resolution via `LOCALAPPDATA` with fallback to `Path.home() / 'AppData/Local'`.
   - Security checks (symlink and junction refusal via Windows APIs / pathlib / os.path).
   - Atomic copy & verification mechanics (temp file staging, SHA-256 verification, copystat).
   - Receipt format (`migration_receipt.txt`) and fast-path idempotency check.
   - Non-destructive policy (never overwrite existing files, never mutate/delete legacy directory).

DO NOT WRITE SOURCE CODE OR MODIFY CODEBASE FILES.
Write your findings and implementation recommendation to `handoff.md` in your state folder (`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_1\handoff.md`).
When complete, notify parent (Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9) via send_message with a concise summary and path to your handoff.md.
