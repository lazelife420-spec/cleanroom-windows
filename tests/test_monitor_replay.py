"""Recorded evidence retains identity, uncertainty, bounds and privacy."""
from copy import deepcopy
from datetime import datetime, timezone
import json

import pytest

from foundry_monitor.replay import (
    MAX_EVENTS, MAX_PROCESSES, Frame, ReplayBuffer, analyze_frames, analyze_incident, prepare_process, validate_incident,
)


def process(pid=42, created=100., **values):
    return {'pid': pid, 'ppid': 1, 'created': created, 'name': 'fixture.exe', 'status': 'running',
            'cpu_percent': 12., 'rss': 2048, 'read_bps': 1024., 'write_bps': 0., **values}


def test_validation_byte_budget_does_not_encode_the_aggregate_payload(monkeypatch):
    from foundry_monitor import replay
    buffer = ReplayBuffer()
    buffer.add_system(system())
    buffer.add_process(inventory(at=2.))
    payload = buffer.incident()
    expected = len(replay._encoded(payload))
    frame_bytes = sum(len(replay._encoded(frame)) for frame in payload['frames'])
    assert expected == len(replay._encoded(dict(payload, frames=[]))) + frame_bytes + len(payload['frames']) - 1
    original = replay._encoded

    def bounded_only(value):
        assert not (isinstance(value, dict) and value.get('frames'))
        return original(value)

    monkeypatch.setattr(replay, '_encoded', bounded_only)
    assert validate_incident(payload) is payload


def test_materialization_cancellation_never_returns_partial_capture():
    import threading
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InterruptedError, match='cancelled'):
        buffer.capture().materialize(cancel=cancel)


def inventory(at=1., rows=None, **values):
    return {'sampled_at': at, 'rows': [process()] if rows is None else rows, 'logical_cpus': 4,
            'recorded_at_utc': '2026-11-04T01:00:00+00:00', **values}


def system(at=1., **values):
    return {'sampled_at': at, 'cpu_percent': 25., 'ram_percent': 50., 'ram_used': 2048,
            'ram_total': 4096, 'disk_read_bps': 128., 'disk_write_bps': 0., 'net_recv_bps': 512.,
            'net_sent_bps': 0., 'gpu_percent': None, **values}


def kinds(frame):
    return [event['kind'] for event in frame.decode()['events']]


def test_real_numeric_values_survive_replay_and_checks_are_cited():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory())
    selected = buffer.add_system(system(1.25))
    result = buffer.analyze(selected.id)
    assert result['context_frame_id'] == first.id and result['context_age_seconds'] == .25
    cpu = next(item for item in result['contributors'] if item['metric'] == 'cpu_percent')
    assert cpu['value'] == 12 and cpu['frame_id'] == first.id and cpu['sampled_at'] == 1
    assert all(item['metric'] not in ('net_recv_bps', 'gpu_percent') for item in result['contributors'])
    payload = buffer.incident(selected_id=selected.id)
    assert analyze_incident(payload, selected.id) == result
    assert analyze_frames(payload['frames'], selected.id) == result
    assert any('Correlation' in text for text in result['limitations'])


def test_native_ticks_keep_restricted_generations_distinct_and_preserve_reuse():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory(rows=[process(created=None, native_created=123456789123456789)]))
    second = buffer.add_process(inventory(2., rows=[process(created=100., native_created=123456789123456789)]))
    assert first.decode()['data']['rows'][0]['identity'] == second.decode()['data']['rows'][0]['identity']
    assert not kinds(second)
    reused = buffer.add_process(inventory(3., rows=[process(created=None, native_created=123456789123456790)]))
    assert kinds(reused) == ['first_observed', 'no_longer_observed']
    assert len({event['identity'] for event in reused.decode()['events']}) == 2
    validate_incident(buffer.incident())


def test_unknown_creation_is_frame_scoped_and_never_infers_lifecycle():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory(rows=[process(created=None)]))
    second = buffer.add_process(inventory(2., rows=[process(created=None)]))
    assert first.decode()['data']['rows'][0]['identity'] != second.decode()['data']['rows'][0]['identity']
    known = buffer.add_process(inventory(3.))
    missing = buffer.add_process(inventory(4., rows=[process(created=None)]))
    assert not kinds(second) and not kinds(known) and not kinds(missing)


def test_process_exit_is_only_a_bounded_observation_between_complete_frames():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory())
    exited = buffer.add_process(inventory(2., rows=[]))
    assert exited.decode()['events'] == [{'kind': 'no_longer_observed', 'frame_id': exited.id,
        'previous_frame_id': first.id, 'pid': 42, 'identity': 'created:42:100', 'name': 'fixture.exe'}]
    assert not buffer.incident(start_at=2.)['frames'][0]['events'], 'A missing supporting frame is not exported as proof.'


def test_lifecycle_metadata_exposes_support_without_decoding_for_eviction_boundary():
    buffer = ReplayBuffer(max_frames=2)
    first = buffer.add_process(inventory())
    exited = buffer.add_process(inventory(2., rows=[]))
    assert exited.summary['lifecycle_references'] == {first.id: {'first_observed': 0, 'no_longer_observed': 1}}
    with pytest.raises(TypeError):
        exited.summary['lifecycle_references'][first.id]['no_longer_observed'] = 999
    buffer.add_system(system(3.))
    assert buffer.get(first.id) is None and buffer.get(exited.id) is exited
    assert not any(previous_id in {frame.id for frame in buffer.frames}
                   for previous_id in exited.summary['lifecycle_references'])
    assert not buffer.incident(selected_id=exited.id)['frames'][0]['events']


@pytest.mark.parametrize('partial', [{'truncated': True}, {'cancelled': True}, {'error': 'query failed'}])
def test_partial_inventory_breaks_lifecycle_lineage(partial):
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    incomplete = buffer.add_process(inventory(2., rows=[], **partial))
    final = buffer.add_process(inventory(3., rows=[]))
    assert incomplete.status == 'partial' and not incomplete.complete
    assert not kinds(incomplete) and not kinds(final)


def test_short_explicit_pause_breaks_lineage_and_rate_continuity():
    now = [1.]
    buffer = ReplayBuffer(clock=lambda: now[0])
    buffer.add_process(inventory())
    now[0] = 1.1
    marker = buffer.mark_gap('process', 'paused')
    resumed = buffer.add_process(inventory(1.2, rows=[process(43)]))
    assert marker.status == 'gap' and marker.decode()['data']['reason'] == 'paused'
    assert kinds(resumed) == ['collection_gap']
    assert resumed.decode()['data']['rows'][0]['cpu_percent'] is None
    assert resumed.decode()['data']['rows'][0]['rate_quality']['cpu_percent'] == 'gap'
    assert not buffer.analyze(marker.id)['contributors']


def test_long_collection_gap_does_not_invent_exits_or_continuous_rates():
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    late = buffer.add_process(inventory(20., rows=[process(44)]))
    assert kinds(late) == ['collection_gap']
    assert late.decode()['data']['rows'][0]['read_bps'] is None
    buffer.add_system(system(20.))
    later = buffer.add_system(system(40.))
    assert later.decode()['data']['cpu_percent'] is None
    assert later.decode()['data']['ram_percent'] == 50


def test_error_retains_no_raw_path_or_endpoint_and_breaks_lifecycle():
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    failure = buffer.add_error('process', r'Secret C:\Private\alice\config and 10.0.0.1', sampled_at=2.)
    assert failure.status == 'error' and 'Secret' not in failure._encoded.decode()
    assert failure.decode()['data'] == {'reason': 'collection_failed'}
    final = buffer.add_process(inventory(3., rows=[]))
    assert kinds(final) == ['collection_gap']


def test_capture_is_privacy_allowlisted_and_does_not_mutate_source():
    source = inventory(rows=[process(executable='C:/Private/account.exe', username='private-owner',
                                    cmdline=['token'], environment={'password': 'secret'},
                                    connections=['private-endpoint'], name='C:/Private/fixture.exe')])
    before = deepcopy(source)
    buffer = ReplayBuffer()
    frame = buffer.add_process(source)
    serialized = json.dumps(buffer.incident())
    assert source == before
    for forbidden in ('Private', 'private-owner', 'password', 'token', 'endpoint', 'executable', 'username'):
        assert forbidden not in serialized
    row = frame.decode()['data']['rows'][0]
    assert row['name'] == 'fixture.exe'
    row['cpu_percent'] = 99
    assert frame.decode()['data']['rows'][0]['cpu_percent'] == 12


def test_worker_preparation_matches_compatible_synchronous_api_without_aliasing_input():
    raw = inventory(rows=[process(executable='C:/Private/fixture.exe', username='private')])
    original = deepcopy(raw)
    prepared = prepare_process(raw)
    assert raw == original
    first = ReplayBuffer().add_process(raw).decode()
    second = ReplayBuffer().add_process(raw, prepared=prepared).decode()
    first.pop('id')
    second.pop('id')
    assert first == second
    assert raw == original
    assert 'executable' not in second['data']['rows'][0] and 'username' not in second['data']['rows'][0]


def test_prepared_bytes_match_canonical_frame_and_do_not_reserialize_rows_at_commit(monkeypatch):
    from foundry_monitor import replay
    raw = inventory(rows=[process(name='quoted-"data":null-λ.exe'), process(43)])
    prepared = prepare_process(raw)
    encode = replay._encoded

    def encode_envelope(value):
        assert not isinstance(value, dict) or 'rows' not in value
        assert not isinstance(value, dict) or 'data' not in value
        return encode(value)

    monkeypatch.setattr(replay, '_encoded', encode_envelope)
    frame = ReplayBuffer().add_process(raw, prepared=prepared)
    assert frame._encoded == encode(frame.decode())
    assert frame.decode()['data']['rows'][0]['name'] == 'quoted-"data":null-λ.exe'


@pytest.mark.parametrize('unknown,gap', [(True, False), (False, True), (True, True)])
def test_frame_specific_changes_do_not_reuse_prepared_bytes(unknown, gap):
    buffer = ReplayBuffer(clock=lambda: 1.)
    raw = inventory(2., rows=[process(created=None if unknown else 100.)])
    prepared = prepare_process(raw)
    if gap:
        buffer.mark_gap('process', 'paused')
    frame = buffer.add_process(raw, prepared=prepared)
    row = frame.decode()['data']['rows'][0]
    if unknown:
        assert row['identity'] == f'unknown:{frame.id}:42'
    assert row['cpu_percent'] == (None if gap else 12.)
    assert row['rate_quality']['cpu_percent'] == ('gap' if gap else 'ok')
    validate_incident(buffer.incident())


def test_preparation_is_single_use_and_cannot_cross_observations():
    raw = inventory()
    prepared = prepare_process(raw)
    with pytest.raises(ValueError, match='different observation'):
        ReplayBuffer().add_process(deepcopy(raw), prepared=prepared)
    ReplayBuffer().add_process(raw, prepared=prepared)
    with pytest.raises(ValueError, match='consumed'):
        ReplayBuffer().add_process(raw, prepared=prepared)
    with pytest.raises(ValueError, match='local query worker'):
        ReplayBuffer().add_process(raw, prepared={'rows': raw['rows']})


@pytest.mark.parametrize('mutation', [
    lambda value: value.update(sampled_at=2.),
    lambda value: value.update(source='psutil fallback'),
    lambda value: value.update(truncated=True),
    lambda value: value['rows'].append(process(43)),
    lambda value: value['rows'][0].update(pid=43),
    lambda value: value['rows'][0].update(created=101.),
    lambda value: value['rows'][0].update(native_created=116444737000000000),
])
def test_prepared_binding_rejects_changed_sample_or_generation(mutation):
    raw = inventory()
    prepared = prepare_process(raw)
    mutation(raw)
    with pytest.raises(ValueError, match='different observation'):
        ReplayBuffer().add_process(raw, prepared=prepared)


def test_prepared_unknown_identity_and_pause_are_finalized_at_commit():
    now = [1.]
    buffer = ReplayBuffer(clock=lambda: now[0])
    raw = inventory(2., rows=[process(created=None)])
    prepared = prepare_process(raw)
    buffer.mark_gap('process', 'paused')
    committed = buffer.add_process(raw, prepared=prepared)
    row = committed.decode()['data']['rows'][0]
    assert row['identity'] == f'unknown:{committed.id}:42'
    assert row['cpu_percent'] is None and row['rate_quality']['cpu_percent'] == 'gap'
    assert raw['rows'][0]['cpu_percent'] == 12
    assert prepare_process(inventory(cached=True)) is None


def test_counter_reset_quality_never_exports_a_numeric_rate():
    buffer = ReplayBuffer()
    frame = buffer.add_process(inventory(rows=[process(rate_quality={'cpu_percent': 'reset', 'read_bps': 'baseline'})]))
    row = frame.decode()['data']['rows'][0]
    assert row['cpu_percent'] is None and row['read_bps'] is None
    assert row['rate_quality']['cpu_percent'] == 'reset' and row['write_bps'] == 0
    assert kinds(frame) == ['counter_reset']
    validate_incident(buffer.incident())


def test_missing_values_are_not_zero_and_invalid_numbers_are_excluded():
    buffer = ReplayBuffer()
    frame = buffer.add_system(system(cpu_percent=float('nan'), disk_read_bps=-1, net_recv_bps=True, ram_percent=None))
    data = frame.decode()['data']
    assert data['cpu_percent'] is None and data['disk_read_bps'] is None and data['net_recv_bps'] is None
    assert data['disk_write_bps'] == 0 and data['quality']['disk_write_bps'] == 'ok'
    assert frame.status == 'partial'
    validate_incident(buffer.incident())


def test_duplicate_cached_or_out_of_order_stream_samples_are_not_new_observations():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory(3.))
    assert buffer.add_process(inventory(4., cached=True)) is None
    assert buffer.add_process(inventory(3.)) is None
    assert buffer.add_process(inventory(2.)) is None
    assert buffer.frames == type(buffer.frames)([first])
    assert buffer.rejected_frames == 3


def test_independent_stream_arrivals_are_sorted_without_claiming_simultaneity():
    buffer = ReplayBuffer()
    newer = buffer.add_system(system(2.))
    earlier = buffer.add_process(inventory(1.))
    assert [frame.id for frame in buffer.frames] == [earlier.id, newer.id]
    assert buffer.analyze(newer.id)['context_age_seconds'] == 1
    validate_incident(buffer.incident())


def test_import_requires_global_capture_time_order_across_streams():
    buffer = ReplayBuffer()
    buffer.add_system(system(1.))
    buffer.add_process(inventory(2.))
    buffer.add_system(system(3.))
    buffer.add_process(inventory(4.))
    payload = buffer.incident()
    payload['frames'].sort(key=lambda frame: frame['stream'])
    assert [frame['sampled_at'] for frame in payload['frames']] == [2., 4., 1., 3.]
    with pytest.raises(ValueError, match='global capture-time order'):
        validate_incident(payload)


def test_late_arrivals_with_equal_time_use_numeric_sequence_tie_order():
    buffer = ReplayBuffer()
    for at in range(1, 10):
        buffer.add_system(system(float(at)))
    later = buffer.add_system(system(10.))
    delayed = buffer.add_process(inventory(9.))
    assert [frame.sampled_at for frame in buffer.frames][-3:] == [9., 9., 10.]
    assert [frame.id.rsplit(':', 1)[1] for frame in buffer.frames][-3:] == ['9', '11', '10']
    assert buffer.frames[-1].id == later.id and buffer.frames[-2].id == delayed.id
    validate_incident(buffer.incident())


@pytest.mark.parametrize('changed_source', [True, False])
def test_provider_or_identity_representation_switch_does_not_invent_lifecycle(changed_source):
    buffer = ReplayBuffer()
    buffer.add_process(inventory(1., rows=[process(native_created=116444737000000000)], source='Windows native'))
    switched = buffer.add_process(inventory(2., rows=[process(native_created=None)],
        source='psutil fallback' if changed_source else 'Windows native'))
    assert not kinds(switched)
    next_frame = buffer.add_process(inventory(3., rows=[],
        source='psutil fallback' if changed_source else 'Windows native'))
    assert kinds(next_frame) == ['no_longer_observed'], 'A fresh same-provider baseline may establish subsequent observation loss.'
    validate_incident(buffer.incident())


def test_import_rejects_forged_lifecycle_on_provider_switch():
    buffer = ReplayBuffer()
    first = buffer.add_process(inventory(1., source='Windows native'))
    buffer.add_process(inventory(2., rows=[], source='Windows native'))
    payload = buffer.incident()
    payload['frames'][-1]['source'] = 'psutil fallback'
    assert payload['frames'][-1]['events'][0]['previous_frame_id'] == first.id
    with pytest.raises(ValueError, match='provider change'):
        validate_incident(payload)


def test_import_enforces_declared_retention_and_handles_huge_integer_safely():
    buffer = ReplayBuffer(retention_seconds=600)
    buffer.add_process(inventory(1.))
    buffer.add_process(inventory(300.))
    payload = buffer.incident()
    payload['retention_seconds'] = 30
    with pytest.raises(ValueError, match='declared retention'):
        validate_incident(payload)
    payload = buffer.incident()
    payload['frames'][0]['data']['rows'][0]['rss'] = 10**400
    with pytest.raises(ValueError, match='counter'):
        validate_incident(payload)


def test_future_stale_and_error_process_samples_are_not_used_for_attribution():
    buffer = ReplayBuffer()
    early = buffer.add_system(system(1.))
    buffer.add_process(inventory(2.))
    assert not buffer.analyze(early.id)['contributors']
    stale = buffer.add_system(system(10.))
    assert not buffer.analyze(stale.id)['contributors']
    buffer.add_error('process', sampled_at=11.)
    unavailable = buffer.add_system(system(11.2))
    assert not buffer.analyze(unavailable.id)['contributors']


def test_anchored_utc_and_captured_utc_are_distinguished():
    buffer = ReplayBuffer(clock=lambda: 100., utc_clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
    first = buffer.add_system(system(102.))
    second = buffer.add_process(inventory(103.))
    assert first.recorded_at_utc == '2026-01-01T00:00:02+00:00'
    assert first.decode()['utc_source'] == 'anchored' and second.decode()['utc_source'] == 'captured'


def test_rolling_time_frame_and_encoded_byte_limits():
    buffer = ReplayBuffer(retention_seconds=30, max_frames=3)
    for at in (1., 2., 3., 4.):
        buffer.add_system(system(at))
    assert len(buffer.frames) == 3 and buffer.evicted_frames == 1
    buffer.add_system(system(40.))
    assert len(buffer.frames) == 1 and buffer.evicted_frames == 4
    assert buffer.bytes_used == sum(frame.byte_size for frame in buffer.frames)
    bounded = ReplayBuffer(max_bytes=4096)
    for at in range(20):
        bounded.add_process(inventory(float(at)))
    assert bounded.bytes_used <= 4096 and bounded.evicted_frames > 0
    bounded.set_retention(60)
    assert bounded.retention_seconds == 60


def test_oversized_frame_is_rejected_visibly_and_does_not_evict_existing_data():
    buffer = ReplayBuffer(max_bytes=4096)
    retained = buffer.add_process(inventory())
    assert buffer.add_process(inventory(2., rows=[process(index) for index in range(100)])) is None
    assert buffer.get(retained.id) is retained and buffer.rejected_frames == 1


def test_high_process_count_is_bounded_and_explicitly_partial():
    buffer = ReplayBuffer()
    frame = buffer.add_process(inventory(rows=[process(index) for index in range(MAX_PROCESSES + 1)]))
    assert frame is not None and frame.status == 'partial'
    assert frame.summary['process_count'] == MAX_PROCESSES
    assert frame.decode()['data']['truncated']
    validate_incident(buffer.incident())


def test_event_storm_is_bounded_and_limit_is_visible():
    buffer = ReplayBuffer()
    buffer.add_process(inventory(rows=[]))
    frame = buffer.add_process(inventory(2., rows=[process(index) for index in range(500)]))
    assert len(frame.decode()['events']) == MAX_EVENTS
    assert frame.summary['events_limited'] and frame.summary['event_counts']['first_observed'] == MAX_EVENTS
    assert any('256-event cap' in text for text in buffer.analyze(frame.id)['limitations'])
    validate_incident(buffer.incident())


def test_analyze_decodes_only_the_selected_and_context_frames(monkeypatch):
    buffer = ReplayBuffer()
    for at in range(1, 100):
        buffer.add_process(inventory(float(at)))
    chosen = buffer.add_system(system(99.2))
    decoded, original = [], Frame.decode

    def counted(frame):
        decoded.append(frame.id)
        return original(frame)

    monkeypatch.setattr(Frame, 'decode', counted)
    buffer.analyze(chosen.id)
    assert len(decoded) == 2


def test_capture_is_lazy_and_preserves_owned_frames_after_eviction(monkeypatch):
    buffer = ReplayBuffer(max_frames=1)
    first = buffer.add_process(inventory())
    original = Frame.decode
    monkeypatch.setattr(Frame, 'decode', lambda _: pytest.fail('GUI capture decoded a payload'))
    captured = buffer.capture(selected_id=first.id)
    monkeypatch.setattr(Frame, 'decode', original)
    buffer.add_process(inventory(2.))
    assert buffer.get(first.id) is None
    assert captured.materialize()['frames'][0]['id'] == first.id


@pytest.mark.parametrize('mutation', [
    lambda p: p.update(schema='unknown'),
    lambda p: p.update(selected_id=[]),
    lambda p: p.update(password='private'),
    lambda p: p['limits'].update(max_bytes=2**32),
    lambda p: p['frames'][0].update(sampled_at=float('inf')),
    lambda p: p['frames'][0].update(complete=False),
    lambda p: p['frames'][0]['data']['rows'][0].update(username='private'),
    lambda p: p['frames'][0]['data']['rows'][0].update(identity='created:99:100'),
    lambda p: p['frames'][0]['data']['rows'][0].update(name='C:/secret.exe'),
    lambda p: p['frames'][0]['data']['rows'][0].update(cpu_percent=101),
    lambda p: p['frames'][0]['data']['rows'][0]['rate_quality'].update(cpu_percent='reset'),
    lambda p: p['frames'].append(deepcopy(p['frames'][0])),
])
def test_import_rejects_unsafe_inconsistent_or_unbounded_payloads(mutation):
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    payload = buffer.incident()
    mutation(payload)
    with pytest.raises(ValueError):
        validate_incident(payload)


def test_import_rejects_lifecycle_assertions_without_supporting_rows():
    buffer = ReplayBuffer()
    buffer.add_process(inventory())
    last = buffer.add_process(inventory(2., rows=[]))
    payload = buffer.incident()
    payload['frames'][-1]['events'][0]['pid'] = 999
    with pytest.raises(ValueError, match='metadata'):
        validate_incident(payload)
    payload = buffer.incident()
    payload['frames'][0]['data']['rows'] = []
    with pytest.raises(ValueError, match='contradicts'):
        validate_incident(payload)
    assert last.summary['event_counts']['no_longer_observed'] == 1


@pytest.mark.parametrize('value', [True, 29, 3601, '300'])
def test_retention_is_explicit_and_strict(value):
    with pytest.raises(ValueError):
        ReplayBuffer(retention_seconds=value)


def test_worker_validation_checks_rows_beyond_cooperative_checkpoint():
    from concurrent.futures import ThreadPoolExecutor
    buffer = ReplayBuffer()
    buffer.add_process(inventory(rows=[process(index) for index in range(600)]))
    payload = buffer.incident()
    original = deepcopy(payload)
    with ThreadPoolExecutor(max_workers=1) as executor:
        assert executor.submit(validate_incident, payload).result(timeout=3) == original
        assert payload == original
        payload['frames'][0]['data']['rows'][-1]['cpu_percent'] = 101
        with pytest.raises(ValueError, match='counter'):
            executor.submit(validate_incident, payload).result(timeout=3)
