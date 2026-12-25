# BRIEFING — 2026-11-14T21:57:00Z

## Mission
Investigate MonitorWindow lifecycle and disposal patterns in tests to resolve the test_monitor_profile_migration teardown crash (0xC0000409).

## 🔒 My Identity
- Archetype: explorer
- Roles: explorer, synthesis
- Working directory: c:\Users\KickA\Final Zero\foundry_monitor
- State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_r2_2
- Original parent: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Milestone: Milestone 1 Iteration 2 (Profile Migration & Backward Compatibility)

## 🔒 Key Constraints
- Read-only investigation — do NOT implement
- Do NOT modify source code
- Stay within assigned scope
- Write all findings and recommendations to handoff.md in state folder

## Current Parent
- Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Updated: not yet

## Investigation State
- **Explored paths**:
  - `tests/test_monitor_window.py` (canonical disposal pattern)
  - `tests/test_monitor_process_lifecycle.py` (worker join and cleanup)
  - `tests/test_monitor_handles.py`, `tests/test_monitor_tray.py` (variadic dispose)
  - `tests/test_monitor_profile_migration.py` (flawed disposal and teardown)
  - `foundry_monitor/window.py` (`closeEvent`, `request_quit`, timers)
  - `foundry_monitor/worker.py` (`QueryWorker` 50ms timer)
  - `foundry_monitor/system_panel.py` (`SystemPanel.shutdown`)
  - `foundry_monitor/session_journal.py` (`SessionJournalPage.shutdown`, `JournalWriter`)
- **Key findings**:
  - `MonitorWindow.closeEvent()` detects pending asynchronous shutdown from `SessionJournalPage.writer`, sets `pending = True`, schedules `QTimer.singleShot(100, self.close)`, and ignores the close event.
  - Without `request_quit()`, event loop pumping (`QApplication.processEvents()`), and waiting for `_shutdown_complete`, the window never actually closes and background timers stay active.
  - On Python interpreter exit, active Qt C++ timers collide with destroyed Python runtime, causing fast-fail crash `0xC0000409` (exit code 1).
  - Calling polymorphic `dispose(*widgets)` that handles `request_quit()`, pumps the event loop until `_shutdown_complete`, shuts down writers/workers, invokes `deleteLater()`, and flushes `DeferredDelete` completely cures the issue (`512 passed, 1 skipped, ExitCode: 0`).
- **Unexplored areas**: None.

## Key Decisions Made
- Formulated exact recommended drop-in `dispose(*widgets)` and `try...finally` wrapped test structure for Worker 1.

## Artifact Index
- handoff.md — Final investigation report
- progress.md — Liveness heartbeat
- DISPATCH.md — Task dispatch log
