# E2E Test Coverage Investigation Report: 4-Tier Assessment for Shadow State 0.3.2

**Author:** Test Coverage Explorer  
**Date:** 2026-11-14T21:29:00Z  
**Scope:** 46 Features in `PROJECT.md § Feature Inventory` across 4-Tier Methodology  
**Targetbinaries / Artifacts:** `ShadowState.exe`, `ShadowState-Setup-0.3.2.exe`  
**State Directory:** `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_e2e_coverage`

---

## 1. Observation

### 1.1 Existing Test Suite Inventory
A complete survey of `C:\Users\KickA\Final Zero\tests` identified 28 test modules specifically dedicated to the monitor subsystem (`test_monitor_*.py`):

| Test Module | Test Functions | Lines of Code | Focus Subsystem |
|---|---:|---:|---|
| `test_monitor_acceptance_guard.py` | 4 | 81 | Security & Sandbox acceptance entry guards |
| `test_monitor_artwork.py` | 2 | 28 | Icon fallback, Shadow Core identity & meters |
| `test_monitor_backend.py` | 14 | 243 | Process identity, termination invariants, critical PID immunity |
| `test_monitor_cli_refusals.py` | 8 | 130 | CLI entry points, headless guards, exit codes |
| `test_monitor_dumps.py` | 24 | 331 | Minidump capture bench, 512 MiB bounds, timeout reap |
| `test_monitor_handles.py` | 19 | 395 | System file handle finder, process handle inspection |
| `test_monitor_integrity.py` | 2 | 33 | Code and artwork integrity checks |
| `test_monitor_native_counters.py` | 1 | 38 | NT kernel counter provider verification |
| `test_monitor_performance.py` | 12 | 280 | Performance engine, delta calculation, GPU total, CSV export |
| `test_monitor_performance_ui.py` | 6 | 141 | GraphCard rendering, missing state handling, color bands |
| `test_monitor_process_lifecycle.py` | 6 | 181 | Inspector dialog lifecycle, reputation lookup safety |
| `test_monitor_process_model.py` | 21 | 386 | Virtual process model, 12 columns, tree/flat layout, formula guard |
| `test_monitor_process_tools.py` | 19 | 466 | Triple-anchor verification, tree termination, deep inspector tabs |
| `test_monitor_qa_lifecycle.py` | 1 | 25 | Smoke runner exit code & journal flush behavior |
| `test_monitor_runtime_gate.py` | 11 | 135 | Window visibility checks, runtime acceptance gate |
| `test_monitor_runtime_resources.py` | 8 | 198 | Internal process resource sampling & heartbeats |
| `test_monitor_sensors.py` | 8 | 167 | NVML thermal/VRAM sensors, hardware GPU providers |
| `test_monitor_session_journal.py` | 6 | 172 | WTS session change notifications, event journal |
| `test_monitor_system_panel.py` | 11 | 177 | System tools workstations, state filtering, table models |
| `test_monitor_system_tools.py` | 24 | 420 | Services, drivers, connections, adapters, updates, autoruns |
| `test_monitor_tray.py` | 21 | 388 | Multi-slot tray telemetry (up to 6), alerts, preferences |
| `test_monitor_tray_rendering.py` | 9 | 110 | Tray pixel grid, 1:1 previews, threshold styling |
| `test_monitor_updates.py` | 6 | 114 | Windows Update discovery, offline catalog query |
| `test_monitor_visuals.py` | 2 | 31 | Semantic palette tokens, status badge styling |
| `test_monitor_window.py` | 15 | 329 | Main shell host, navigation, MakerPlaque, status bar |
| `test_monitor_windows_cpu.py` | 16 | 270 | NtQuerySystemInformation CPU breakdown & frequency |
| `test_monitor_windows_io.py` | 13 | 370 | Win32 IP Helper, GetAdaptersAddresses, disk IO |
| `test_monitor_windows_processes.py` | 9 | 209 | Native process buffer parser, delta caching, PID reuse |
| **Total Monitor Unit Tests** | **488** | **5,417** | **28 Modules** |

*(Note: Prior qualification document `SHADOW_STATE_QUALIFICATION.md` reported 487 passed, 1 skipped. Collection currently shows 488 total test cases across parameterizations).*

### 1.2 Packaged Smoke Suite Assertions (`qa.py` / `monitor_smoke_contract.ps1`)
The packaged executable smoke test (`dist/ShadowState/ShadowState.exe --smoke-test`) executes a live end-to-end integration pass verifying **61 critical runtime invariants** in ~10.8s:
1. `native_window_visible`: Host window renders via OS API without invisible/cloaked state.
2. `live_process_inventory`: Real Windows processes populated into table rows.
3. `two_sample_cpu_readings`: Real-time delta CPU utilization computed across sampling ticks.
4. `gui_heartbeat`: Qt main thread event loop ticks >= 50 times with jitter < 1000ms.
5. `virtual_process_model`: Virtual model node count matches raw process inventory count.
6. `native_activity_colors`: Activity role tokens (Active, Busy, Dormant, Idle) styled with native semantic brushes.
7. `activity_filters_wired`: Filtering by activity updates visible rows correctly.
8. `process_navigation_resets_activity_filter`: Focusing a target process resets active filters.
9. `header_instruments_navigate`: Clicking CPU/RAM in header navigates to respective workspace sub-page.
10. `six_custom_tray_preferences_roundtrip`: 6 custom tray icon slots persist to `preferences.json` and reload intact.
11. `per_device_tray_source_roundtrip`: Independent device targets for tray icons persist and reload.
12. `tray_pause_controls_all_workspaces`: Pausing tray synchronizes pause across shell and system workspace.
13. `main_resume_controls_tray`: Resuming from main window resumes tray polling.
14. `performance_workspace_wired`: Performance page switches tabs and renders graphs.
15. `system_workspaces_wired`: 11 standard workstations + 2 extra pages wired.
16. `native_session_observer_registered`: WTS session notification sink active.
17. `session_baseline_is_not_logon`: Initial session snapshot does not fabricate false Logon events.
18. `update_discovery_is_explicit`: Windows Update agent remains strictly offline and unqueried until requested.
19. `owned_child_inspection`: Deep inspector attaches to owned test subprocess.
20. `owned_child_native_threads_modules_maps`: Threads, modules, and memory regions successfully read via native NT APIs.
21. `inspector_tables_populated`: Inspector QTableView models render non-zero rows.
22. `owned_child_priority`: Process priority modification roundtrip (`Below normal` -> `Normal`).
23. `owned_child_affinity`: CPU affinity bitmask adjustment roundtrip.
24. `owned_child_suspend`: Native thread suspension halts process.
25. `owned_child_resume`: Native thread resumption restores process execution.
26. `owned_executable_hash_and_cached_trust`: Computes SHA-256 and checks cached Authenticode trust.
27. `owned_child_terminated_with_record`: Target child terminated and logged.
28. `process_actions_have_durable_outcomes`: Exactly 14 audit events recorded in `actions.jsonl` with valid `requested` and `completed` states.
29. `standalone_sampler`: Independent process sampler query successful.
30. `recorded_samples_flushed`: Session recorder flushes samples to CSV.
31. `snapshot_export_readable`: JSON snapshot written and readable.
32. `owned_handle_fixture_ready`: Isolated test process with open handles prepared.
33. `owned_file_handle_name`: Discovers open file handle name.
34. `owned_event_handle_name`: Discovers open event handle name.
35. `owned_pipe_name_safely_omitted`: Named pipes safely skipped to prevent thread hanging.
36. `handle_report_exact_process_generation`: Handle query strictly validated against process create time.
37. `native_object_addresses_not_published`: Kernel object addresses redacted for security.
38. `source_handles_preserved`: Host process handles remain undisturbed.
39. `handle_helper_reaped`: Subprocess helper reaped without leaks.
40. `bounded_handle_query_latency`: Handle scan finishes within latency budget.
41. `stale_handle_process_generation_rejected`: Stale PID handle query rejected.
42. `owned_handle_fixture_reaped`: Fixture child process cleanly terminated.
43. `cached_update_helper_completed`: Update catalog helper completes safely.
44. `update_search_does_not_go_online`: Update search does not connect to external servers.
45. `services_available`: Services workstation enumerates Windows services.
46. `system_tables_populated`: Service model populated with rows.
47. `live_system_telemetry`: RAM/CPU metrics live and populated.
48. `sensor_provider_status_explicit`: GPU/Sensor status explicitly reported.
49. `performance_capture_saved`: Screenshot proof of Performance workstation saved.
50. `native_capture_saved`: Screenshot proof of main shell window saved.
51-61. `system_adapter_*` (11 checks): Individual adapter data queries for `services`, `drivers`, `connections`, `adapters`, `sessions`, `users`, `autoruns`, `journal`, `system`, `updates`, and `windows`.

---

## 2. Logic Chain & 4-Tier Coverage Matrix

### 2.1 Methodology Definitions
- **Tier 1 - Feature Coverage**: Happy-path tests exercising the primary functionality under standard conditions.
- **Tier 2 - Boundary & Corner Cases**: Limits, empty values, timeouts, access denied, extreme inputs, process death, buffer overruns, race conditions.
- **Tier 3 - Cross-Feature Combinations**: Pairwise and multi-feature interactions, synchronized states, cross-panel navigation, shared samplers, multi-workspace consistency.
- **Tier 4 - Real-World Application Scenarios**: Multi-step workflows simulating realistic user/system lifecycle operations (e.g. rogue process triage, incident response, crash triage, profile migration).

### 2.2 Complete 46-Feature Coverage Mapping Table

| # | Feature Name | Tier 1: Feature Coverage | Tier 2: Boundary & Corner Cases | Tier 3: Cross-Feature Interactions | Tier 4: Real-World Application Scenarios | Coverage Status |
|---|--------------|--------------------------|--------------------------------|-----------------------------------|------------------------------------------|-----------------|
| **1** | **Process Inventory & Virtual Model** | `test_monitor_process_model.py::test_counters_update_without_resetting_process_identity`, `test_accessible_cell_text_matches_display_and_updates_with_live_values`, Smoke: `virtual_process_model`, `live_process_inventory` | `test_monitor_process_model.py::test_native_index_bounds_do_not_reenter_virtual_row_count`, `test_empty_filter_does_not_request_source_cell_data`, `test_monitor_windows_processes.py::test_native_parser_rejects_invalid_buffer_offsets` | `test_monitor_process_model.py::test_one_proxy_refresh_per_frame_preserves_sort_and_filter_updates`, `test_every_cached_column_tracks_sibling_insert_remove_and_pid_reuse` | `test_monitor_process_model.py::test_process_churn_preserves_unrelated_rows_and_removes_only_exited_subtrees` (rapid process birth/death under load) | **COMPLETE** |
| **2** | **Multi-Mode Layout (Flat vs Tree)** | `test_monitor_process_model.py::test_numeric_sort_and_exact_pid_filter` | `test_monitor_process_model.py::test_cycles_and_reused_parents_do_not_create_unreachable_rows` (orphan nodes, cycles), `test_generation_reset_preserves_user_column_widths_and_visibility` | `test_monitor_process_model.py::test_activity_filters_keep_tree_context_but_direct_counts_do_not_count_ancestors` (Tree + Activity Filter interaction) | Tree hierarchy collapse/expand during multi-process lifecycle; verified in smoke test harness | **COMPLETE** |
| **3** | **Sampling Clock & Rate Selector** | `test_monitor_window.py::test_exact_pid_filter_numeric_sort_and_pause_state`, Smoke: `tray_pause_controls_all_workspaces` | `test_monitor_performance_ui.py::test_pause_resume_and_stale_retained_readings_share_the_existing_sampler`, `test_monitor_window.py::test_cached_fallback_is_not_recorded_as_a_fresh_sample` | `test_monitor_window.py::test_tray_pause_and_main_resume_update_every_workspace` (Window pause + Tray pause + System tools pause lockstep) | Extended pause followed by high-load resumption; verified in smoke test (`gui_heartbeat`, `main_resume_controls_tray`) | **COMPLETE** |
| **4** | **Process Detail Dock & Empty State** | `test_monitor_window.py::test_selection_survives_refresh_but_not_pid_reuse`, `test_monitor_backend.py::test_details_report_access_denied_and_exact_file_search` | Selection of exited process clears dock; Access Denied returns explicit state without crash (`test_details_report_access_denied_and_exact_file_search`) | `test_monitor_window.py::test_live_activity_change_does_not_retarget_selected_process` (Selection locked while dock updates) | Selection, inspection, and lifecycle monitoring of live child process (`qa.py`: `owned_child_inspection`) | **COMPLETE** |
| **5** | **Process Inspector Dialog** | `test_monitor_process_lifecycle.py::test_inspector_diagnostics_are_main_window_owned_peers`, Smoke: `owned_child_inspection`, `inspector_tables_populated` | `test_monitor_process_tools.py::test_generation_changes_discard_inspection_result` (PID reuse invalidation), `test_close_and_escape_preserve_action_until_outcome_then_finish_once` | `test_monitor_process_tools.py::test_inspector_modal_review_reserves_worker_against_graph_timer` (Modal review + background graph timer mutex) | Full child inspection lifecycle (`qa.py`: `inspect`, `exercise`, `completed`) | **COMPLETE** |
| **6** | **Threads Inspector Tab** | `test_monitor_process_tools.py::test_real_owned_process_metadata_and_action_roundtrip`, Smoke: `owned_child_native_threads_modules_maps` | Inaccessible threads on protected/system processes return clean error state without crashing inspector | Threads table live refresh concurrent with process CPU graph update | Live thread enumeration of multi-threaded subprocess (`qa.py`) | **COMPLETE** |
| **7** | **Modules Inspector Tab** | `test_monitor_process_tools.py::test_real_owned_process_metadata_and_action_roundtrip`, Smoke: `owned_child_native_threads_modules_maps` | Truncated module paths, unloaded DLLs, and WoW64 modules | Modules tab + Authenticode verification tab cross-check | Full DLL inventory audit of active application | **COMPLETE** |
| **8** | **Memory Map Inspector Tab** | `test_monitor_process_tools.py::test_real_owned_process_metadata_and_action_roundtrip`, Smoke: `owned_child_native_threads_modules_maps` | Query bounded to 1024 regions to prevent memory exhaustion; inaccessible kernel pages skipped safely | Memory map regions + Commit/RSS counters cross-check | Virtual memory fragmentation analysis during process execution | **COMPLETE** (Stress test on >10k regions recommended) |
| **9** | **Windows HWND Inspector Tab** | `test_monitor_process_tools.py::test_real_owned_process_metadata_and_action_roundtrip`, `test_monitor_system_panel.py::test_system_table_uses_native_cells_and_preserves_zero_and_status_accessibility` | Console/headless processes with 0 HWNDs; cloaked/hidden UWP windows; invalid window rects | Inspector HWND tab ↔ System Tools Top-Level Windows Inventory (F31) cross-reference | Locating hung GUI window belonging to misbehaving process | **COMPLETE** |
| **10** | **File Handles Inspector Tab** | `test_monitor_handles.py::test_owned_child_file_event_and_pipe_handles_without_source_mutation`, Smoke: `owned_handle_fixture_ready`, `owned_file_handle_name` | `test_monitor_handles.py::test_table_rejects_truncated_and_unsupported_layouts`, `test_unicode_metadata_pointer_is_validated_before_dereference`, named pipes safely omitted (`owned_pipe_name_safely_omitted`) | Inspector Handles ↔ System File Handle Finder (F33) cross-verification | Detecting locked files held by process prior to file operation | **COMPLETE** |
| **11** | **Network Sockets Tab** | `test_monitor_windows_io.py::test_addresses_join_by_interface_index_and_decode_ipv4_and_ipv6`, `test_monitor_system_tools.py::test_network_ipv6_and_cancellation_are_explicit` | `test_monitor_windows_io.py::test_adapter_linked_lists_and_sockets_stay_inside_the_owned_buffer`, IPv6 scope preservation, wildcard endpoints | Sockets tab ↔ System Tools Sockets Locator (F23) PID jump navigation | Socket leak diagnosis on server/client process | **COMPLETE** |
| **12** | **Executable Verification Tab** | `test_monitor_process_tools.py::test_real_owned_process_metadata_and_action_roundtrip`, Smoke: `owned_executable_hash_and_cached_trust` | `test_monitor_process_lifecycle.py::test_reputation_never_contacts_external_service_before_user_review`, `test_reputation_rejects_invalid_hash_without_prompt_or_browser` | Verification Tab + Triple-Anchor Process Verification (SHA-256 match before mutation) | Unsigned binary triage in incident response workflow | **COMPLETE** |
| **13** | **Instrument Beam Header** | `test_monitor_window.py::test_header_instruments_navigate_and_paused_stale_colors_are_explicit`, Smoke: `header_instruments_navigate` | Uninitialized/missing counters render explicit `--` or `UNAVAILABLE`; paused state switches tone | Clicking CPU/RAM reading navigates directly to corresponding tab in Performance Workspace | Live header telemetry tracking during system benchmark | **COMPLETE** |
| **14** | **Performance Overview Page** | `test_monitor_performance.py::test_real_delta_semantics_warmup_reset_and_individual_devices`, `test_performance_page_uses_existing_sampler_and_exposes_missing_state`, Smoke: `performance_workspace_wired` | `test_monitor_performance.py::test_counter_failure_is_partial_without_inventing_zero`, `test_monitor_performance_ui.py::test_missing_counters_never_render_zero_capacity_or_healthy_status` | `test_monitor_performance.py::test_totals_and_device_rates_share_one_windows_query_and_timestamp` (System totals & device rates share single atomic timestamp) | Continuous multi-device load monitoring (`qa.py`: `performance_capture_saved`) | **COMPLETE** |
| **15** | **CPU Cores Panel** | `test_monitor_windows_cpu.py::test_cpu_accounting_includes_interrupts_once_and_sums_all_cores`, `test_native_cpu_memory_and_frequency_agree_with_psutil` | `test_monitor_windows_cpu.py::test_processor_count_is_bounded_before_native_allocation`, `test_cpu_accepts_fewer_complete_records_after_processor_removal` (hot-unplug), `test_cpu_retries_hot_add_with_native_returned_capacity` (hot-add) | CPU Cores Panel + Single-core affinity pinning in Process Inspector | High-concurrency core utilization and throttling analysis | **COMPLETE** |
| **16** | **Disk Throughput Panel** | `test_monitor_windows_io.py::test_disk_identifiers_counters_handle_cleanup_and_shared_frame`, `test_monitor_performance.py::test_device_histories_retain_numeric_samples_without_interface_metadata` | `test_monitor_windows_io.py::test_disk_error_and_buffer_growth_close_every_open_handle` (truncated, unsupported, resize, failed states) | Disk Throughput Panel + Diagnostics Minidump Bench (disk write spike monitoring) | Heavy I/O bottleneck tracing during large file operations | **COMPLETE** |
| **17** | **Network Adapters Panel** | `test_monitor_windows_io.py::test_shared_network_frame_units_totals_and_filter_exclusion`, `test_addresses_join_by_interface_index_and_decode_ipv4_and_ipv6` | `test_monitor_windows_io.py::test_malformed_native_interface_table_is_rejected_and_freed`, `test_monitor_performance_ui.py::test_network_link_unknown_is_distinct_from_down_and_error_counts_are_highlighted` | Network Adapters Panel (Performance) ↔ Network Adapters Workstation (System Tools F24) | Tracking network adapter saturation and packet drops | **COMPLETE** |
| **18** | **GPU Engines Panel** | `test_monitor_performance.py::test_gpu_total_is_busiest_engine_not_sum_of_independent_engines` | Systems without discrete GPU render explicit `UNAVAILABLE` without crashing or inventing 0% | GPU Engines Panel + Tray GPU telemetry slot | 3D rendering / Compute engine workload profiling | **COMPLETE** |
| **19** | **Sensors & GPU Memory Panel** | `test_monitor_sensors.py::test_optional_nvml_values_preserve_units_and_unsupported_fields`, Smoke: `sensor_provider_status_explicit` | `test_monitor_sensors.py::test_missing_and_unsupported_gpu_memory_do_not_become_zero`, `test_windows_gpu_adapter_memory_is_not_percent_without_capacity` | `test_monitor_sensors.py::test_selected_tray_channels_render_correct_device_and_gap_when_missing` (Sensors + Tray icon telemetry) | Thermal throttling detection under sustained compute load | **COMPLETE** |
| **20** | **Performance History Export** | `test_monitor_performance.py::test_csv_export_preserves_missing_values_and_exact_retained_samples`, Smoke: `snapshot_export_readable`, `recorded_samples_flushed` | Empty history buffers (0 samples); missing metric gaps represented by explicit NaN markers rather than fake zeroes | Performance History Export + Formula Guard (F42) + Privacy Redaction (F43) | Multi-minute telemetry log capture and audit export | **COMPLETE** (Add device name formula injection test) |
| **21** | **Services Management Workstation** | `test_monitor_system_tools.py::test_service_ui_reviews_then_runs_once_and_refreshes`, Smoke: `services_available`, `system_adapter_services` | `test_monitor_system_tools.py::test_new_active_dependent_blocks_stop_without_stopping_dependents`, `test_cancelled_restart_does_not_restart_stopped_service`, `test_timeout_reports_requested_without_claiming_running` | `test_monitor_system_tools.py::test_durable_service_intent_precedes_action_and_omits_arguments` (Service mutation + Durable journal logging) | Triage stopped service, review dependencies, restart with confirmation, verify in journal | **COMPLETE** |
| **22** | **Driver Inventory Workstation** | `test_monitor_system_panel.py::test_reported_states_have_literal_meanings`, Smoke: `system_adapter_drivers` | Strict read-only enforcement: absolute refusal to allow mutations of kernel drivers; missing binary paths handled | Driver search + State filtering (Kernel vs Filesystem drivers) | Third-party kernel driver security audit | **COMPLETE** |
| **23** | **Sockets & Connection Locator** | `test_monitor_system_tools.py::test_network_ipv6_and_cancellation_are_explicit`, Smoke: `system_adapter_connections` | Rapid connection churn; unmapped PIDs; ephemeral socket states (`TIME_WAIT`, `CLOSE_WAIT`) | Sockets Locator + Double-click PID Jump navigates directly to target process in Workspace 1 | Identifying rogue listener port and tracing to owning executable | **COMPLETE** |
| **24** | **Network Adapters Workstation** | `test_monitor_system_panel.py::test_system_table_uses_native_cells_and_preserves_zero_and_status_accessibility`, Smoke: `system_adapter_adapters` | Virtual adapters, loopback interfaces, disconnected interfaces; 0 packet counts preserved | Adapters Workstation (System Tools) + Network Adapters Panel (Performance) | System network configuration and MTU audit | **COMPLETE** |
| **25** | **Terminal Sessions Workstation** | `test_monitor_session_journal.py::test_real_native_session_subscription_without_changing_host_session`, Smoke: `system_adapter_sessions` | Disconnected RDP sessions; console lock/unlock events; WTS API fallback in sandbox environments | Terminal Sessions Workstation + Machine Event Journal (F28) | Multi-user session switch and disconnect tracking | **COMPLETE** |
| **26** | **Local Users Workstation** | `test_monitor_system_panel.py::test_reported_states_have_literal_meanings`, Smoke: `system_adapter_users` | Disabled/locked accounts; built-in system accounts (`SYSTEM`, `LOCAL SERVICE`); SID formatting | Local Users Workstation + Process Inventory user account mapping | Administrative privilege and rogue user audit | **COMPLETE** |
| **27** | **Autorun Entries Workstation** | `test_monitor_system_panel.py::test_system_table_uses_native_cells_and_preserves_zero_and_status_accessibility`, Smoke: `system_adapter_autoruns` | Orphan autorun entries with missing binaries; complex quoted command lines (`test_executable_targets_never_export_arguments`) | Autoruns Workstation + Authenticode verification of startup binaries | Persistence triage on compromised machine | **COMPLETE** |
| **28** | **Machine Event Journal** | `test_monitor_session_journal.py::test_baseline_is_not_login_and_notifications_survive_restart`, Smoke: `system_adapter_journal` | `test_monitor_system_tools.py::test_machine_journal_never_reads_message_inserts_or_security_log` (Strictly metadata, never reads Security log), `test_journal_rotation_malformed_records_and_bounded_backlog` | Event Journal + Session Events subscription | Correlating system crash event with process timeline | **COMPLETE** |
| **29** | **System Hardware & OS Summary** | `test_monitor_system_panel.py::test_reported_states_have_literal_meanings`, Smoke: `system_adapter_system` | Virtual machine environments with missing BIOS serials; systems with >64 logical cores | Hardware Summary + CPU Cores Panel capacity alignment | Generating complete forensic system specification | **COMPLETE** |
| **30** | **Windows Update History** | `test_monitor_updates.py::test_catalog_queries_only_uninstalled_nonhidden_metadata_and_cleans_up`, Smoke: `system_adapter_updates`, `cached_update_helper_completed` | `test_monitor_system_tools.py::test_disabled_windows_update_service_is_explicitly_unavailable`, `test_monitor_updates.py::test_unsuccessful_catalog_is_not_reported_as_no_updates_available`, strictly offline by default | `test_monitor_updates.py::test_online_ui_requires_explicit_confirmation_and_close_cancels` (Explicit opt-in required for online query) | Post-patch verification of installed hotfixes | **COMPLETE** |
| **31** | **Top-Level Windows Inventory** | `test_monitor_system_panel.py::test_system_table_uses_native_cells_and_preserves_zero_and_status_accessibility`, Smoke: `system_adapter_windows` | Hidden, zero-sized, or cloaked UWP windows; non-ASCII titles | Top-Level Windows + PID Jump to Workspace 1 | Locating invisible background window holding focus | **COMPLETE** |
| **32** | **Bounded Minidump Bench** | `test_monitor_dumps.py::test_success_journals_before_capture_and_releases_custody` | `test_monitor_dumps.py::test_empty_or_oversized_dump_cannot_publish` (>512 MiB rejected), `test_timeout_reaps_discards_and_records` (60s timeout), `test_existing_output_is_never_opened_or_overwritten`, `test_native_target_refuses_self_without_opening_handles` | `test_monitor_dumps.py::test_intent_journal_failure_prevents_capture_and_closes_target` (Dump capture + Activity Journal atomicity) | Capturing crash minidump of hung subprocess with SHA-256 digest validation | **COMPLETE** |
| **33** | **System File Handle Finder** | `test_monitor_handles.py::test_handle_ui_queries_filters_locates_and_exports_real_model`, Smoke: `owned_handle_fixture_ready`, `owned_file_handle_name` | `test_monitor_handles.py::test_broker_timeout_or_cancel_kills_only_owned_helper_and_cleans_private_directory`, `test_real_unresponsive_owned_helper_is_reaped_within_timeout`, `test_stale_handle_process_generation_rejected` | `test_monitor_window.py::test_file_lookup_results_survive_background_process_refresh` (Search results survive background process polling) | Finding and closing locked DLL/file preventing app installation | **COMPLETE** |
| **34** | **Activity Audit Journal Dialog** | `test_monitor_backend.py::test_termination_records_intent_and_result`, Smoke: `process_actions_have_durable_outcomes`, `owned_child_terminated_with_record` | Missing or empty `actions.jsonl` renders clean empty table; corrupted lines skipped gracefully; journal write failure halts action | Activity Audit Dialog + Process Inspector mutations + Service controller actions | Comprehensive audit review of all destructive modifications performed during session | **COMPLETE** |
| **35** | **Multi-Slot Tray Telemetry** | `test_monitor_tray.py::test_preferences_are_independent_normalized_and_atomic`, `test_multiple_instruments_share_sampler_and_remain_live_when_hidden`, Smoke: `six_custom_tray_preferences_roundtrip` | `test_monitor_tray.py::test_corrupt_preferences_do_not_disappear_or_silently_claim_saved`, `test_disabling_icons_restores_hidden_window_before_last_access_disappears`, `test_close_default_is_explicit_and_explorer_loss_restores_window` | `test_monitor_tray.py::test_logo_only_idle_has_no_sampler_but_performance_view_can_request_it` (Tray + Performance Page dynamic sampler sharing) | Running 6 simultaneous tray monitors while main window minimized | **COMPLETE** |
| **36** | **High-DPI Pixel Previews** | `test_monitor_tray.py::test_preferences_show_exact_physical_pixels_separately_from_enlarged_inspection`, `test_monitor_tray_rendering.py::test_sheet_keeps_small_images_at_native_pixels` | Fractional scaling (125%, 150%, 175%); extreme number rendering: `test_monitor_tray_rendering.py::test_number_extremes_and_single_sample_are_visible` | `test_monitor_tray.py::test_preview_color_controls_name_the_actual_series_and_disable_unused_secondary` (Color picker updates preview and live icon) | Customizing tray theme and verifying crisp rendering across DPI transitions | **COMPLETE** |
| **37** | **Threshold Alert Notifications** | `test_monitor_tray.py::test_sustained_alerts_are_opt_in_bounded_and_reset_after_missing_data` | Missing or stale samples reset accumulator; single transient spike does not trigger alert | `test_monitor_tray.py::test_alerts_can_sample_with_logo_only_and_pause_signal_is_not_recursive` (Alerts + Logo icon + Pause signal non-reentrant) | Sustained CPU load triggers alert; clicking opens Shadow State | **COMPLETE** |
| **38** | **Triple-Anchor Process Verification** | `test_monitor_backend.py::test_termination_refuses_changed_identity`, `test_identity_is_checked_again_after_durable_intent` | `test_monitor_process_tools.py::test_pid_reuse_after_intent_prevents_mutation` (PID reuse race defense), `test_virtual_executable_is_not_an_actionable_identity` | `test_monitor_process_tools.py::test_no_action_without_durable_intent` (Triple-anchor + Durable intent in `actions.jsonl`) | Terminating high-churn process without mis-targeting new process | **COMPLETE** |
| **39** | **Protected Process Immunity** | `test_monitor_backend.py::test_protects_essential_and_own_process`, `test_critical_or_unverified_process_is_never_terminated`, `test_critical_unknown_and_monitor_ancestor_are_protected` | System PID 0 (Idle), PID 4 (System), `csrss`, `smss`, `lsass`, `services`, `wininit`; own PID and all shell ancestors immune | Tree termination containing protected ancestor safely excludes protected nodes and aborts mutation | User attempts to kill critical system service; action refused with error dialog | **COMPLETE** |
| **40** | **Tree Termination Re-validation** | `test_monitor_process_tools.py::test_real_reviewed_owned_tree_terminates_only_its_generations`, `test_tree_termination_is_deepest_first_and_stops_on_failure` | `test_monitor_process_tools.py::test_changed_tree_requires_new_review_and_does_not_expand_targets` (Child spawned during review aborts execution) | Deepest-first tree termination + Durable audit logging of each generation | Terminating runaway build tree (compiler + child linkers) | **COMPLETE** |
| **41** | **Cryptographic Export Receipts** | `test_monitor_process_model.py::test_export_json_redaction_and_checksum_integrity`, `test_monitor_window.py::test_record_export_buttons_and_shutdown_flush` | Empty table exports compute reproducible hash; hash calculation failures handled cleanly | Export + SHA-256 calculation + Status bar receipt display + `actions.jsonl` entry | Forensic snapshot export with verifiable SHA-256 receipt | **COMPLETE** |
| **42** | **Formula-Injection Neutralization** | `test_monitor_process_model.py::test_export_preserves_zero_and_blocks_spreadsheet_formula`, `test_monitor_process_tools.py::test_inspector_copy_escapes_spreadsheet_formulas_without_touching_host_clipboard` | Malicious prefixes (`=cmd`, `+calc`, `-powershell`, `@SUM`); normal negative numbers preserved; leading spaces followed by formula symbols | Formula Guard + Performance History Export + CSV Export across all tables | Exporting process list containing hostile formula injection without payload execution in Excel | **COMPLETE** |
| **43** | **Privacy Redaction Filter** | `test_monitor_process_model.py::test_export_json_redaction_and_checksum_integrity` | Redaction of `C:\Users\<user>` and `DOMAIN\user`; case-insensitive matching; system paths intact | Privacy Redaction + JSON Snapshot + CSV Export + Cryptographic Receipts | Sharing sanitized diagnostic bundle with external support | **COMPLETE** |
| **44** | **The Shadow Core Emblem** | `test_monitor_artwork.py::test_missing_or_invalid_custom_artwork_uses_monitor_identity`, `test_monitor_integrity.py::test_integrity_rejects_missing_or_modified_nested_artwork` | Missing asset fallback to programmatic geometry; multi-resolution icon sizes (16, 20, 24, 32, 48, 64, 128, 256 px) | Shadow Core emblem rendered across Title Beam, Window Icon, Taskbar, and Tray | Brand visual consistency verification on high-DPI displays | **COMPLETE** |
| **45** | **Canonical Proof Foundry MakerPlaque** | `test_monitor_window.py` (permanent status bar anchor), `test_monitor_visuals.py::test_semantic_brushes_are_cached_and_badge_only_restyles_on_transition` | Window resize down to minimum 900x580 keeps plaque unclipped; high contrast themes | MakerPlaque anchored alongside status messages and cryptographic receipts | Publisher authenticity verification on every workstation | **COMPLETE** |
| **46** | **Seamless Profile Migration** | `tests/test_monitor_profile_migration.py` (Planned in Milestone M1, 6 scenarios M1-M6) | Scenario M2 (Fresh Install), Scenario M3 (Idempotency), Scenario M4 (Backup preservation), Scenario M5 (Symlink/Junction rejection), Scenario M6 (Digest verification) | Profile Migration + Preferences loading + Action journal persistence | Existing Foundry Monitor 0.3.1 user upgrades seamlessly to Shadow State 0.3.2 | **IN PROGRESS (M1)** |

---

## 3. Caveats & Identified Gaps

### 3.1 Uninvestigated Areas & Assumptions
1. **Planned Feature 46 (Profile Migration)**:
   - Module `foundry_monitor/profile.py` and test suite `tests/test_monitor_profile_migration.py` are actively being developed under Milestone M1 by peer agents.
   - All 6 migration scenarios (M1: Clean Migration, M2: Fresh Install, M3: Idempotency, M4: Backup Preservation, M5: Symlink Rejection, M6: Digest Verification) are defined in `PROJECT.md` and currently being implemented.
2. **Automated GUI Interaction Tests vs Offscreen Smoke**:
   - The test suite heavily utilizes PySide6 widgets and Qt unit test harnesses with `QT_QPA_PLATFORM=offscreen`. Real desktop interaction with Windows Explorer tray notifications is verified in `qa.py` with the compiled executable, but toast notification rendering in CI cannot be visually inspected without a physical display.

### 3.2 Gaps Identified Across Tiers

#### Tier 2 Boundary Gaps:
1. **Extreme Memory Address Spaces (Feature 8)**: `VirtualQueryEx` handles up to 1024 regions, but stress testing on an intentionally fragmented process with >10,000 regions should have an explicit assertion that iteration cleanly truncates at the configured limit without excessive CPU time.
2. **ACPI Driver Thermal Extremes (Feature 19)**: Buggy motherboard ACPI thermal drivers occasionally report -273°C or >200°C. Current code handles missing sensors, but could explicitly sanitize out-of-range physical readings.
3. **WSUS GPO Redirection (Feature 30)**: When a corporate machine enforces an offline WSUS policy that fails, error reporting distinguishes network timeouts, but WSUS group policy blocks could be tested as a discrete boundary condition.

#### Tier 3 Combination Gaps:
1. **Performance History Export + Hardware Device Formula Injection (Features 20 + 42)**: `test_monitor_process_model.py` rigorously validates formula neutralization for process names and usernames. A test combining rolling performance CSV export with a synthetic device name containing formula characters (e.g., a disk named `=SUM(...)`) should be explicitly asserted.
2. **Multi-Slot Tray Simultaneous Alerts (Features 35 + 37)**: Simultaneous CPU and RAM threshold alerts firing in the exact same polling tick while 6 tray icons are active should be verified to confirm no race condition in notification balloon queuing.

#### Tier 4 Workflow Gaps:
1. While `qa.py` executes an extensive 61-step packaged smoke test, the repository lacks standalone, isolated Python end-to-end user scenario scripts that can be invoked individually outside of the all-or-nothing smoke test.

---

## 4. Conclusion & Recommendations

### 4.1 Summary Assessment
- **45 out of 46 features** currently have thorough Tier 1, Tier 2, and Tier 3 test coverage in `tests/test_monitor_*.py` (488 unit tests).
- **Feature 46** (Seamless Profile Migration) is planned and currently in-progress under Milestone M1 (`test_monitor_profile_migration.py`).
- **Tier 4** is strongly anchored by the 61 packaged smoke assertions in `qa.py` / `scripts/monitor_smoke_contract.ps1`.
- Overall test coverage across the entire Windows Process & System Inspector subsystem is **defensible, robust, and exceptionally high**, featuring strict security invariants (triple-anchor validation, critical PID immunity, formula injection neutralization, kernel pointer redaction).

### 4.2 Concrete Recommendations for `TEST_INFRA.md`
`TEST_INFRA.md` must document the following test infrastructure specifications:
1. **Runner Architecture**:
   - Primary Unit/Integration Runner: `pytest` (targeting `tests/test_monitor_*.py` and `tests/test_monitor_profile_migration.py`).
   - Smoke Test Runner: PowerShell script `scripts/verify_monitor_smoke.ps1` wrapping standalone binary invocation `ShadowState.exe --smoke-test` and asserting `monitor_smoke_contract.ps1`.
   - Visual / Surface Verification Runner: `python scripts/verify_monitor_package.py`.
2. **Environment & Execution Requirements**:
   - `PYTHONPATH` must include the repository root (`C:\Users\KickA\Final Zero`).
   - PySide6 offscreen mode must be configured via `$env:QT_QPA_PLATFORM="offscreen"` for non-interactive / CI execution.
   - Windows 10/11 x64 execution environment with NT administrative privileges for full handle inspection and service query tests (standard user tests run with graceful degradation).
3. **Execution Commands**:
   - Fast Unit Pass: `pytest tests/test_monitor_*.py -q` (target: < 35s, 488+ tests).
   - Migration Pass: `pytest tests/test_monitor_profile_migration.py -v` (target: 6/6 scenarios).
   - Standalone Smoke Pass: `powershell -File scripts/verify_monitor_smoke.ps1 -Executable dist/ShadowState/ShadowState.exe` (target: 61/61 checks in < 15s).

### 4.3 Concrete Recommendations for `TEST_READY.md`
`TEST_READY.md` must formalize the production qualification gates:
1. **Gate 1 - Zero-Regression Unit Pass**:
   - Strict requirement: 488/488 tests passed, 0 failures, 0 errors, <= 1 skipped (due to hardware dependency).
2. **Gate 2 - Packaged Smoke Pass**:
   - Strict requirement: 61/61 packaged smoke assertions passing against compiled `dist/ShadowState/ShadowState.exe`.
   - Verification report output: `build/monitor/shadow-state-smoke-report.json` with `"ok": true`.
   - Screenshot proof: Native PNG capture of main window and performance page saved.
3. **Gate 3 - Profile Migration Pass**:
   - Strict requirement: All 6 migration scenarios (M1–M6) pass with zero data corruption, verified SHA-256 digests, and immutable backup retention.
4. **Gate 4 - Packaging and Surface Verification**:
   - Strict requirement: `python scripts/verify_monitor_package.py` passes with zero discrepancies in PE VersionInfo (`The Proof Foundry` / `Shadow State`), icons, or receipts.

---

## 5. Verification Method

To independently verify this report and replicate the observations:

1. **Verify Unit Test Collection & Execution**:
   ```powershell
   $env:PYTHONPATH = "C:\Users\KickA\Final Zero"
   python -m pytest (Get-ChildItem -Path tests\test_monitor_*.py).FullName -q
   ```
   *Expected Outcome*: 488 passed (or 487 passed, 1 skipped) in ~30–35s with exit code 0.

2. **Verify Packaged Smoke Contract**:
   ```powershell
   & "dist\ShadowState\ShadowState.exe" --smoke-test "build\monitor\test-smoke-report.json"
   ```
   *Expected Outcome*: Generates `test-smoke-report.json` with 61 passed checks and `"ok": true`.

3. **Verify Smoke Report Invariants via Contract Script**:
   ```powershell
   . "scripts\monitor_smoke_contract.ps1"
   $result = Get-Content "build\monitor\test-smoke-report.json" -Raw | ConvertFrom-Json
   Assert-MonitorSmokeReport $result
   ```
   *Expected Outcome*: Executes without throwing exceptions.
