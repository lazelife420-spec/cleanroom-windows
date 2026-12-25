## 2026-11-14T21:43:21Z
You are Challenger 2 for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification.

Working Directory: c:\Users\KickA\Final Zero\foundry_monitor
State Folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_challenger_m1_2

MANDATORY READING:
1. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md (Read this FIRST!)
2. c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\SCOPE.md
3. c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md
4. Worker 1 Handoff:
   c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_1\handoff.md

YOUR MISSION:
Adversarially challenge and stress-test the concurrency, race condition, and fault-tolerance behavior of `foundry_monitor/profile.py`.
Write an empirical challenge harness script or pytest tests in your state folder (do NOT modify source files in `foundry_monitor/`).
Test concurrency and race conditions:
1. Multithreaded race: Spawn 20 concurrent threads all executing `ensure_migrated()` and `profile_dir()` simultaneously on the same base directory. Confirm exactly 1 migration receipt is written, 0 exceptions, 0 corrupted files, and all threads receive the exact same profile directory.
2. Multiprocess race: Spawn concurrent Python subprocesses calling `ensure_migrated(base_dir=...)` with the shared lock file.
3. Mid-migration interruptions and lock cleanup: Verify no stale lock states prevent subsequent migration calls.
4. Verify non-destructive merge: If target directory already contains newer files, concurrent migrations never overwrite them.

REPORTING:
Write your complete challenger report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_challenger_m1_2\handoff.md`.
You MUST include an explicit verdict: `APPROVE` (challenge passed) or `REQUEST_CHANGES` (defect discovered).
When done, notify parent (Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9) via send_message with your verdict and findings.
