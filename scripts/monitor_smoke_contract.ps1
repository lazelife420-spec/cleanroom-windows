# Shared contract for packaged, installed and upgraded Monitor smoke reports.
function Assert-MonitorSmokeReport([object]$Result) {
    if ($Result.ok -ne $true -or $Result.error) { throw 'Monitor smoke reports failure.' }
    $required = @('native_window_visible','live_process_inventory','two_sample_cpu_readings','gui_heartbeat',
        'virtual_process_model','six_custom_tray_preferences_roundtrip','tray_pause_controls_all_workspaces',
        'main_resume_controls_tray','performance_workspace_wired','system_workspaces_wired',
        'owned_child_inspection','owned_child_native_threads_modules_maps','inspector_tables_populated',
        'owned_child_priority','owned_child_affinity','owned_child_suspend','owned_child_resume',
        'owned_executable_hash_and_cached_trust','owned_child_terminated_with_record',
        'process_actions_have_durable_outcomes','standalone_sampler','recorded_samples_flushed',
        'snapshot_export_readable','services_available','system_tables_populated','live_system_telemetry',
        'performance_capture_saved','native_capture_saved')
    $required += @('per_device_tray_source_roundtrip','native_session_observer_registered',
        'session_baseline_is_not_logon','update_discovery_is_explicit','cached_update_helper_completed',
        'update_search_does_not_go_online','sensor_provider_status_explicit',
        'owned_handle_fixture_ready','owned_file_handle_name','owned_event_handle_name','owned_pipe_name_safely_omitted',
        'handle_report_exact_process_generation','native_object_addresses_not_published','source_handles_preserved',
        'handle_helper_reaped','bounded_handle_query_latency','stale_handle_process_generation_rejected',
        'owned_handle_fixture_reaped')
    $required += @('native_activity_colors','activity_filters_wired',
        'process_navigation_resets_activity_filter','header_instruments_navigate')
    $required += @('services','drivers','connections','adapters','sessions','users','autoruns','journal',
        'system','updates','windows') | ForEach-Object { 'system_adapter_' + $_ }
    foreach ($name in $required) {
        $matches = @($Result.checks | Where-Object { $_.name -ceq $name })
        if ($matches.Count -ne 1 -or $matches[0].passed -ne $true) {
            throw "Monitor smoke required check missing or failed: $name"
        }
    }
    if (@($Result.checks | Where-Object { $_.passed -ne $true }).Count) {
        throw 'Monitor smoke contains a failed check.'
    }
}
