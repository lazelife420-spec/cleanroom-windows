"""UI fixtures are illustrative data, never presented as live qualification."""
import os
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTableWidget

from foundry_monitor.replay_panel import EvidenceTableModel, OverviewPage, ReplayTimeline


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def frame(key, stream, timestamp, data=None, status='ok', events=(), interval_ms=1000):
    data = data or {}
    raw = {'id': key, 'stream': stream, 'sampled_at': timestamp,
           'recorded_at_utc': f'2026-01-01T00:{int(timestamp)//60:02}:{int(timestamp)%60:02}Z',
           'status': status, 'interval_ms': interval_ms, 'complete': status == 'ok',
           'data': data, 'events': list(events)}
    counts, references = {}, {}
    for event in events:
        counts[event['kind']] = counts.get(event['kind'], 0) + 1
        if event['kind'] in ('first_observed', 'no_longer_observed') and event.get('previous_frame_id'):
            previous = references.setdefault(event['previous_frame_id'], {})
            previous[event['kind']] = previous.get(event['kind'], 0) + 1
    summary = dict(data, interval_ms=interval_ms, event_counts=counts, lifecycle_references=references)
    return SimpleNamespace(**{k: raw[k] for k in ('id', 'stream', 'sampled_at', 'recorded_at_utc', 'status')},
                           summary=summary, decode=lambda: raw)


def process(pid=100, created=10, cpu=3):
    return {'pid': pid, 'ppid': 0, 'name': f'fixture-{pid}', 'created': created,
            'native_created': str(created), 'identity': f'{pid}:{created}', 'identity_quality': 'created',
            'cpu_percent': cpu, 'rss': 2048, 'read_bps': 100, 'write_bps': 200, 'status': 'running'}


class BufferFixture:
    retention_seconds = 300

    def __init__(self, frames=()):
        self.frames = list(frames)

    def get(self, key):
        return next((item for item in self.frames if item.id == key), None)

    def analyze(self, key):
        selected = self.get(key)
        candidates = [item for item in self.frames if item.stream == 'process' and item.sampled_at <= selected.sampled_at]
        context = candidates[-1] if candidates else None
        return {'frame_id': key, 'contributors': [] if context is None else [
            dict(identity=row['identity'], pid=row['pid'], name=row['name'], metric='cpu_percent',
                 value=row['cpu_percent'], unit='%', frame_id=context.id, sampled_at=context.sampled_at,
                 recorded_at_utc=context.recorded_at_utc) for row in context.decode()['data']['rows']],
            'context_frame_id': context.id if context else None,
            'context_age_seconds': selected.sampled_at-context.sampled_at if context else None,
            'limitations': ['Sampled process CPU contribution; correlation is not proof of causation.']}

    def incident(self, start_at=None, end_at=None, selected_id=None):
        return {'frames': [item.decode() for item in self.frames
                           if (start_at is None or item.sampled_at >= start_at)
                           and (end_at is None or item.sampled_at <= end_at)], 'selected_id': selected_id}

    def capture(self, **kwargs):
        captured = self.incident(**kwargs)
        return SimpleNamespace(materialize=lambda: captured)


@pytest.fixture
def panel(app):
    source = BufferFixture([frame('p1', 'process', 10, {'rows': [process()]}),
                            frame('s1', 'system', 11, {'cpu_percent': 20, 'ram_percent': 40})])
    widget = OverviewPage(source)
    yield widget, source
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_empty_collection_is_unavailable_and_has_no_incident(app):
    page = OverviewPage(BufferFixture())
    try:
        assert 'UNAVAILABLE' in page.collection_state.text()
        assert not page.scrubber.isEnabled()
        assert not page.save_button.isEnabled() and not page.export_button.isEnabled()
        assert page.selected_data is None
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_scrub_retains_exact_sample_and_process_detail_during_new_arrivals(panel):
    page, source = panel
    assert not page.is_replay and page.selected_frame_id == 's1'
    page.select_frame('p1')
    assert page.is_replay and page.selected_data['id'] == 'p1'
    page._process_detail(page.process_model.index(0, 0))
    detail = page.detail.toPlainText()
    source.frames.append(frame('p2', 'process', 12, {'rows': [process(created=30, cpu=99)]}))
    page.refresh()
    assert page.selected_frame_id == 'p1'
    assert page.process_model.rows[0]['created'] == 10
    assert page.detail.toPlainText() == detail
    page.return_live()
    assert not page.is_replay and page.selected_frame_id == 'p2'
    assert page.process_model.rows[0]['created'] == 30


def test_process_exit_remains_inspectable_in_recorded_frame(panel):
    page, source = panel
    page.select_frame('p1')
    source.frames.append(frame('p2', 'process', 12, {'rows': []}))
    page.refresh()
    assert page.process_model.rowCount() == 1
    assert page.process_model.rows[0]['pid'] == 100
    page.return_live()
    assert page.process_model.rowCount() == 0


def test_pinned_expired_sample_is_not_silently_retargeted_or_exported(panel):
    page, source = panel
    page.select_frame('p1')
    source.frames[:] = [frame('p2', 'process', 400, {'rows': [process(200)]})]
    page.refresh()
    assert page.selected_frame_id == 'p1'
    assert page.selected_data['data']['rows'][0]['pid'] == 100
    assert 'outside rolling retention' in page.timestamp.text()
    assert not page.save_button.isEnabled() and not page.export_button.isEnabled()


def test_collection_state_and_replay_state_are_independent(panel):
    page, _ = panel
    page.select_frame('p1')
    for state in ('LIVE', 'PAUSED', 'RECORDING', 'ERROR', 'UNAVAILABLE'):
        page.set_collection_state(state, 'Collector fixture state')
        assert state in page.collection_state.text()
        assert 'REPLAY' in page.view_state.text()
        assert page.collection_detail.text() == 'Collector fixture state'
    page.set_collection_state('PAUSED')
    page.return_live()
    assert 'PAUSED' in page.collection_state.text()
    assert page.pause_button.text() == 'Resume collection'


def test_process_csv_state_does_not_mask_collection_errors(panel):
    page, _ = panel
    page.set_collection_state('LIVE')
    page.set_recording(True)
    assert 'RECORDING' in page.collection_state.text()
    page.set_collection_state('ERROR', 'No current samples')
    assert 'ERROR' in page.collection_state.text()
    assert 'process CSV active' in page.collection_state.text()
    assert 'RECORDING' not in page.collection_state.text()


def test_actions_only_emit_requests_and_selected_incident_bounds(panel):
    page, source = panel
    source.frames.insert(0, frame('old', 'system', 0, {'cpu_percent': 1}))
    source.frames.append(frame('later', 'system', 80, {'cpu_percent': 20}))
    page.refresh()
    page.range.setCurrentIndex(page.range.findData(30))
    page.select_frame('s1')
    saves, exports, pauses, records, opens, retentions = [], [], [], [], [], []
    page.saveRequested.connect(saves.append)
    page.exportRequested.connect(exports.append)
    page.pauseRequested.connect(lambda: pauses.append(True))
    page.recordRequested.connect(lambda: records.append(True))
    page.openRequested.connect(lambda: opens.append(True))
    page.retentionChanged.connect(retentions.append)
    page.save_button.click()
    page.request_export()
    page.pause_button.click()
    page.record_button.click()
    page.open_button.click()
    page.retention.setCurrentIndex(page.retention.findData(600))
    assert saves[0].materialize() == exports[0].materialize()
    assert saves[0].materialize()['selected_id'] == 's1'
    assert all(item['sampled_at'] <= 11 for item in saves[0].materialize()['frames'])
    assert pauses == records == opens == [True]
    assert retentions == [600]


def test_historical_tables_offer_no_live_actions(panel):
    page, _ = panel
    page.select_frame('p1')
    assert page.processes.editTriggers() == page.processes.EditTrigger.NoEditTriggers
    assert page.processes.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu
    assert page.processes.actions() == []
    assert 'RECORDED' in page.view_state.text().upper()
    page._process_detail(page.process_model.index(0, 0))
    assert 'read-only evidence' in page.detail.toPlainText()


def test_contributor_lists_cite_actual_process_sample_and_skew(panel):
    page, _ = panel
    assert page.contributor_model.rows[0]['frame_id'] == 'p1'
    assert 'process sample p1' in page.coverage.text()
    assert '1.000s' in page.coverage.text()
    page._contributor_detail(page.contributor_model.index(0, 0))
    assert '"frame_id": "p1"' in page.detail.toPlainText()
    assert 'correlation is not causation' in page.detail.toPlainText()


def test_timeline_and_slider_support_keyboard_selection(panel):
    page, _ = panel
    page.show()
    page.scrubber.setFocus()
    QTest.keyClick(page.scrubber, Qt.Key.Key_Left)
    assert page.is_replay and page.selected_frame_id == 'p1'
    page.timeline.setFocus()
    QTest.keyClick(page.timeline, Qt.Key.Key_End)
    assert page.selected_frame_id == 's1'


def test_large_inventory_uses_virtual_rows_not_widgets(panel):
    page, source = panel
    source.frames.append(frame('large', 'process', 12, {'rows': [process(pid, cpu=1) for pid in range(10000)]}))
    page.refresh()
    assert isinstance(page.process_model, EvidenceTableModel)
    assert page.process_model.rowCount() == 10000
    assert not page.findChildren(QTableWidget)
    assert page.process_model.index(9999, 1).data() == '9999'


def test_notable_observations_are_factual_and_have_selectable_citations(panel):
    page, source = panel
    source.frames.extend([frame('hot', 'system', 13, {'cpu_percent': 92}),
                          frame('gap', 'process', 14, status='gap'),
                          frame('life', 'process', 15, {'rows': [process()]},
                                events=[{'kind': 'first_observed', 'previous_frame_id': 'p1'}, {'kind': 'counter_reset'}])])
    page.refresh()
    rows = page.events_model.rows
    assert any(row['frame_id'] == 'hot' and '92.0%' in row['description'] for row in rows)
    assert any(row['frame_id'] == 'gap' and 'gap' in row['description'] for row in rows)
    assert any(row['frame_id'] == 'life' and 'first observed' in row['description'] for row in rows)
    page.select_frame(rows[0]['frame_id'])
    assert page.is_replay and page.selected_frame_id == rows[0]['frame_id']


def test_timeline_builds_from_metadata_without_decompressing_history(app):
    graph = ReplayTimeline()
    def must_not_decode():
        raise AssertionError('Timeline decoded full historical payload')
    frames = [frame(f's{i}', 'system', i, {'cpu_percent': i % 100}) for i in range(3600)]
    for item in frames:
        item.decode = must_not_decode
    graph.set_frames(frames, 'CPU')
    assert len(graph.points) == 3600
    graph.resize(600, 150)
    image = graph.grab().toImage()
    assert not image.isNull()
    graph.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_real_core_incident_reopens_and_scrubs_without_revalidating(panel, monkeypatch):
    from foundry_monitor import replay
    from datetime import datetime, timezone
    page, live = panel
    source = replay.ReplayBuffer(clock=lambda: 100, utc_clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
    first = source.add_process({'sampled_at': 100, 'logical_cpus': 4, 'rows': [process()]})
    second = source.add_system({'sampled_at': 101, 'cpu_percent': 35, 'ram_percent': 42})
    payload = source.incident(selected_id=first.id)
    before = list(live.frames)
    page.set_incident(payload)
    assert page.imported and page.is_replay
    assert page.selected_frame_id == first.id
    assert page.process_model.rows[0]['pid'] == 100
    assert not page.range.isEnabled()
    assert 'opened incident' in page.view_state.text()
    def forbidden(*_):
        raise AssertionError('Scrubbing repeated whole-incident validation')
    monkeypatch.setattr(replay, 'validate_incident', forbidden)
    page.select_frame(second.id)
    assert page.selected_frame_id == second.id
    assert '35.0%' in page.metric_reading.text()
    assert page.contributor_model.rows[0]['frame_id'] == first.id
    page.return_live()
    assert live.frames == before and not page.imported
    assert page.selected_frame_id == 's1'


def test_invalid_incident_does_not_replace_open_view(panel):
    page, _ = panel
    page.select_frame('p1')
    with pytest.raises(ValueError):
        page.set_incident({'frames': []})
    assert not page.imported
    assert page.selected_frame_id == 'p1'


def test_real_capture_emits_without_materializing_on_ui_thread(app, monkeypatch):
    from foundry_monitor.replay import IncidentCapture, ReplayBuffer
    source = ReplayBuffer(clock=lambda: 100)
    source.add_process({'sampled_at': 100, 'rows': [process()]})
    page = OverviewPage(source)
    emitted = []
    page.exportRequested.connect(emitted.append)
    def forbidden(*_):
        raise AssertionError('Incident materialized on UI thread')
    monkeypatch.setattr(IncidentCapture, 'materialize', forbidden)
    try:
        page.request_export()
        assert len(emitted) == 1 and isinstance(emitted[0], IncidentCapture)
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_unavailable_selected_metric_never_falls_forward_to_future_sample(panel):
    page, source = panel
    source.frames.append(frame('later', 'system', 30, {'gpu_percent': 95}))
    page.refresh()
    page.select_frame('p1')
    page.metric_selector.setCurrentText('GPU busiest engine')
    assert 'Unavailable' in page.metric_reading.text()
    assert '95' not in page.metric_reading.text()
    page.select_frame('later')
    assert '95.0%' in page.metric_reading.text()


def test_actual_retention_and_capacity_loss_are_visible(panel):
    page, source = panel
    source.bytes_used, source.max_bytes = 1024*1024, 32*1024*1024
    source.evicted_frames, source.rejected_frames = 20, 3
    page.refresh()
    assert '1.0s retained' in page.span.text()
    assert '1.0/32 MiB' in page.span.text()
    assert '20 evicted' in page.span.text() and '3 rejected' in page.span.text()


def test_evicted_process_context_cannot_remain_as_a_contributor(app):
    from foundry_monitor.replay import ReplayBuffer
    source = ReplayBuffer(max_frames=3, clock=lambda: 1)
    process_frame = source.add_process({'sampled_at': 1, 'rows': [process()]})
    system = source.add_system({'sampled_at': 2, 'cpu_percent': 25, 'ram_percent': 50})
    page = OverviewPage(source)
    try:
        page.select_frame(system.id)
        assert page.contributor_model.rows
        assert all(row['frame_id'] == process_frame.id for row in page.contributor_model.rows)
        source.add_system({'sampled_at': 3, 'cpu_percent': 30})
        source.add_system({'sampled_at': 4, 'cpu_percent': 35})
        page.refresh()
        assert source.get(process_frame.id) is None and source.get(system.id) is not None
        assert page.selected_frame_id == system.id
        assert page.contributor_model.rows == [] and page.process_model.rows == []
        assert 'no usable process context' in page.coverage.text()
        assert 'No preceding process sample' in page.evidence_limits.toPlainText()
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_latest_retained_data_never_has_a_live_view_label(panel):
    page, _ = panel
    for state in ('PAUSED', 'ERROR', 'UNAVAILABLE'):
        page.set_collection_state(state)
        assert not page.is_replay
        assert 'LIVE' not in page.view_state.text()
        assert 'retained' in page.view_state.text()
    page.set_collection_state('LIVE')
    assert page.view_state.text() == 'LIVE VIEW'


def test_evidence_limits_are_collapsible_without_hiding_missing_context(panel):
    page, _ = panel
    assert page.evidence_limits.isHidden()
    page.limits_toggle.click()
    assert not page.evidence_limits.isHidden()
    assert 'correlation' in page.evidence_limits.toPlainText()
    page.limits_toggle.click()
    assert page.evidence_limits.isHidden()


def test_csv_privacy_is_distinct_from_replay_allowlist(panel):
    page, _ = panel
    assert page.disclosure.text().startswith('Replay snapshots')
    assert 'usernames and full executable paths' in page.record_button.toolTip()


@pytest.mark.parametrize('times,values,interval,should_connect', [
    ([0, 5, 10], [40, 40, 40], 5000, True),
    ([0, 1, 2, 3, 4], [40, 40, None, 40, 40], 1000, False),
])
def test_timeline_renders_legal_slow_samples_but_preserves_missing_gaps(app, times, values, interval, should_connect):
    graph = ReplayTimeline()
    try:
        graph.resize(408, 150)
        graph.set_frames([frame(f's{i}', 'system', timestamp, {'cpu_percent': value}, interval_ms=interval)
                          for i, (timestamp, value) in enumerate(zip(times, values))], 'CPU')
        image = graph.grab().toImage()
        middle = image.width() // 2
        green = any(image.pixelColor(x, y).green() > image.pixelColor(x, y).red() + 35
                    for x in range(middle-2, middle+3) for y in range(10, image.height()-27))
        assert green is should_connect
    finally:
        graph.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_import_preserves_numeric_sample_order_at_equal_capture_time(app):
    from foundry_monitor.replay import ReplayBuffer
    source = ReplayBuffer(clock=lambda: 0)
    for timestamp in range(5):
        source.add_process({'sampled_at': timestamp, 'rows': [process()]})
        source.add_system({'sampled_at': timestamp, 'cpu_percent': 25})
    page = OverviewPage(BufferFixture())
    try:
        page.set_incident(source.incident())
        assert [int(item.id.rsplit(':', 1)[1]) for item in page._frames] == list(range(1, 11))
        assert page.selected_frame_id.endswith(':10')
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_lifecycle_markers_require_retained_predecessor_without_full_decode(app, monkeypatch):
    from foundry_monitor.replay import Frame, ReplayBuffer
    source = ReplayBuffer(max_frames=3, clock=lambda: 1)
    prior = source.add_process({'sampled_at': 1, 'rows': [process()]})
    observed = source.add_process({'sampled_at': 2, 'rows': [process(), process(200)]})
    source.add_system({'sampled_at': 2.5, 'cpu_percent': 20})
    page = OverviewPage(source)
    try:
        assert any(row['frame_id'] == observed.id and 'first observed' in row['description'] for row in page.events_model.rows)
        source.add_system({'sampled_at': 3, 'cpu_percent': 25})
        assert source.get(prior.id) is None and source.get(observed.id) is not None
        page.refresh()
        assert not any('first observed' in row['description'] for row in page.events_model.rows)
        assert any(row['frame_id'] == observed.id and 'evidence boundary' in row['description'] for row in page.events_model.rows)
        page.select_frame(observed.id)
        assert 'supporting sample ' + prior.id in page.detail.toPlainText()
        assert 'excluded from incident export' in page.detail.toPlainText()
        def forbidden(*_):
            raise AssertionError('Notable observation refresh decoded a full frame')
        monkeypatch.setattr(Frame, 'decode', forbidden)
        page._update_events()
        assert any('evidence boundary' in row['description'] for row in page.events_model.rows)
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_state_diff_subpanel_tracks_spawn_exit_pid_reuse_and_delta_rates(app):
    from datetime import datetime, timezone
    from foundry_monitor.replay import ReplayBuffer

    source = ReplayBuffer(clock=lambda: 100.0, utc_clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
    f1 = source.add_process({
        'sampled_at': 100.0,
        'logical_cpus': 4,
        'rows': [
            dict(process(100, created=10, cpu=10.0), rate_quality={'cpu_percent': 'ok', 'read_bps': 'ok', 'write_bps': 'ok'}),
            dict(process(200, created=20, cpu=5.0), rate_quality={'cpu_percent': 'ok', 'read_bps': 'ok', 'write_bps': 'ok'}),
        ],
    })
    f2 = source.add_process({
        'sampled_at': 102.0,
        'logical_cpus': 4,
        'rows': [
            dict(process(100, created=10, cpu=42.5), rate_quality={'cpu_percent': 'ok', 'read_bps': 'ok', 'write_bps': 'ok'}),
            dict(process(200, created=99, cpu=80.0), rate_quality={'cpu_percent': 'baseline', 'read_bps': 'ok', 'write_bps': 'ok'}),
            dict(process(300, created=30, cpu=12.0), rate_quality={'cpu_percent': 'baseline', 'read_bps': 'ok', 'write_bps': 'ok'}),
        ],
    })
    page = OverviewPage(source)
    try:
        page.select_frame(f2.id)
        page.evidence_tabs.setCurrentWidget(page.diff_panel)
        assert page.diff_model.rowCount() >= 3
        changes = {row['change']: row for row in page.diff_model.rows}
        assert '! PID REUSED' in changes and changes['! PID REUSED']['pid'] == 200
        assert '+ Spawned' in changes and changes['+ Spawned']['pid'] == 300
        assert 'Δ Changed' in changes and changes['Δ Changed']['cpu_delta'] == '+32.50%'
        assert 'DIFF' in page.diff_status.text()

        assert page.focus_target_in_replay({
            'pid': 100,
            'name': 'fixture-100',
            'generation_key': 'created:100:10',
            'identity_quality': 'created',
            'last_frame_id': f1.id,
        })
        assert page.selected_frame_id == f1.id
        assert 'TRACE LOCK REPLAY FOCUS' in page.detail.toPlainText()
    finally:
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
