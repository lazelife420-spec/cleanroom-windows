"""State Diff, ProcessGenerationKey, and uncertainty-respecting delta tests."""
import threading
import time

import pytest

from foundry_monitor.replay import ReplayBuffer
from foundry_monitor.replay_diff import ProcessGenerationKey, diff_incident, diff_process_frames
from foundry_monitor import replay_storage as storage


def test_process_generation_key_matches_live_and_replay_forms():
    native_a = ProcessGenerationKey.from_row({'pid': 123, 'native_created': 999999999}, 'frame:1')
    native_b = ProcessGenerationKey.from_row({'pid': 123, 'native_created': 999999999}, 'frame:9')
    reused = ProcessGenerationKey.from_row({'pid': 123, 'native_created': 1000000001}, 'frame:9')
    unknown_a = ProcessGenerationKey.from_row({'pid': 123}, 'frame:1')
    unknown_b = ProcessGenerationKey.from_row({'pid': 123}, 'frame:2')
    assert native_a.key == 'native:123:999999999'
    assert native_a.matches(native_b)
    assert not native_a.matches(reused)
    assert not unknown_a.is_known
    assert not unknown_a.matches(unknown_b)


def test_state_diff_detects_spawn_exit_pid_reuse_and_rate_quality_uncertainty():
    buf = ReplayBuffer()
    f1 = buf.add_process({
        'sampled_at': 10.0,
        'logical_cpus': 4,
        'source': 'Windows native',
        'rows': [
            {'pid': 100, 'native_created': 1000, 'name': 'stay.exe', 'cpu_percent': 10.0, 'rss': 1000,
             'read_bps': 50.0, 'write_bps': 20.0,
             'rate_quality': {'cpu_percent': 'ok', 'read_bps': 'ok', 'write_bps': 'ok'}},
            {'pid': 200, 'native_created': 2000, 'name': 'exiting.exe', 'cpu_percent': 5.0, 'rss': 500},
            {'pid': 300, 'native_created': 3000, 'name': 'old_pid300.exe', 'cpu_percent': 2.0, 'rss': 400},
        ],
    })
    f2 = buf.add_process({
        'sampled_at': 11.0,
        'logical_cpus': 4,
        'source': 'Windows native',
        'rows': [
            {'pid': 100, 'native_created': 1000, 'name': 'stay.exe', 'cpu_percent': 25.0, 'rss': 2048,
             'read_bps': None, 'write_bps': 80.0,
             'rate_quality': {'cpu_percent': 'ok', 'read_bps': 'reset', 'write_bps': 'ok'}},
            {'pid': 300, 'native_created': 3500, 'name': 'new_pid300.exe', 'cpu_percent': 12.0, 'rss': 900},
            {'pid': 400, 'native_created': 4000, 'name': 'spawned.exe', 'cpu_percent': 4.0, 'rss': 700},
        ],
    })
    buf.add_system({'sampled_at': 10.0, 'cpu_percent': 15.0, 'ram_percent': 40.0,
                    'ram_used': 4000, 'ram_total': 10000, 'disk_read_bps': 100.0, 'disk_write_bps': 0.0,
                    'net_recv_bps': 0.0, 'net_sent_bps': 0.0})
    buf.add_system({'sampled_at': 11.0, 'cpu_percent': 35.0, 'ram_percent': 45.0,
                    'ram_used': 4500, 'ram_total': 10000, 'disk_read_bps': 250.0, 'disk_write_bps': 0.0,
                    'net_recv_bps': 0.0, 'net_sent_bps': 0.0})
    incident = buf.incident(selected_id=f2.id)
    diff = diff_incident(incident, f1.id, f2.id)

    assert diff['comparable'] and diff['lifecycle_comparable']
    assert [row['pid'] for row in diff['spawned']] == [400]
    assert [row['pid'] for row in diff['exited']] == [200]
    assert len(diff['pid_reused']) == 1 and diff['pid_reused'][0]['pid'] == 300
    assert diff['pid_reused'][0]['previous_name'] == 'old_pid300.exe'
    assert diff['pid_reused'][0]['new_name'] == 'new_pid300.exe'

    stay = diff['changed'][0]
    assert stay['pid'] == 100
    assert stay['deltas']['cpu_percent'] == pytest.approx(15.0)
    assert stay['deltas']['rss'] == 1048
    assert stay['deltas']['read_bps'] is None
    assert stay['quality']['read_bps'] == 'reset'
    assert stay['deltas']['write_bps'] == pytest.approx(60.0)
    assert diff['system']['comparable']
    assert diff['system']['metrics']['cpu_percent']['delta'] == pytest.approx(20.0)


def test_state_diff_refuses_lifecycle_over_gap_or_unknown_generation():
    now = iter([2.0, 2.0, 3.0]).__next__
    buf = ReplayBuffer(clock=now)
    f1 = buf.add_process({'sampled_at': 1.0, 'logical_cpus': 4, 'rows': [{'pid': 10, 'name': 'u.exe'}]})
    g1 = buf.mark_gap('process', 'paused')
    incident = buf.incident(selected_id=f1.id)
    gap_diff = diff_incident(incident, f1.id, g1.id)
    assert gap_diff['comparable'] is False
    assert gap_diff['spawned'] == [] and gap_diff['exited'] == []

    # Direct partial frames should mark lifecycle_comparable=False
    buf2 = ReplayBuffer()
    p1 = buf2.add_process({'sampled_at': 1.0, 'logical_cpus': 4, 'truncated': True,
                           'rows': [{'pid': 10, 'native_created': 11, 'name': 'a.exe'}]})
    p2 = buf2.add_process({'sampled_at': 2.0, 'logical_cpus': 4, 'truncated': False,
                           'rows': [{'pid': 20, 'native_created': 22, 'name': 'b.exe'}]})
    inc2 = buf2.incident()
    partial_diff = diff_incident(inc2, p1.id, p2.id)
    assert partial_diff['comparable'] is True
    assert partial_diff['lifecycle_comparable'] is False
    assert partial_diff['spawned'] == [] and partial_diff['exited'] == []


def test_large_incident_save_and_cancellation_are_fast(tmp_path):
    buf = ReplayBuffer()
    rows = [
        {'pid': idx + 10, 'native_created': 10_000 + idx, 'name': f'worker_{idx % 12}.exe',
         'cpu_percent': float(idx % 50), 'rss': 1024 * 1024 + idx,
         'read_bps': 100.0, 'write_bps': 200.0}
        for idx in range(500)
    ]
    for step in range(8):
        buf.add_process({'sampled_at': 1.0 + step, 'logical_cpus': 4, 'rows': rows})
    incident = buf.incident()
    path = tmp_path / 'large-incident.json'
    t0 = time.monotonic()
    receipt = storage.save_incident(path, incident)
    save_ms = (time.monotonic() - t0) * 1000
    assert receipt['bytes'] > 500_000
    assert save_ms < 2000, f'Save took {save_ms:.1f} ms'

    # Cancellation during active streaming on a background thread must complete <= 150 ms
    cancel = threading.Event()
    err_holder = []

    def target():
        try:
            storage.save_incident(tmp_path / 'cancelled-large.json', incident, cancel=cancel)
        except Exception as exc:
            err_holder.append(exc)

    worker = threading.Thread(target=target)
    t_cancel_start = time.monotonic()
    worker.start()
    time.sleep(0.015)
    cancel.set()
    worker.join(timeout=1.0)
    elapsed_ms = (time.monotonic() - t_cancel_start) * 1000
    assert not worker.is_alive()
    assert len(err_holder) == 1 and isinstance(err_holder[0], InterruptedError)
    assert elapsed_ms < 150, f'Cancellation took {elapsed_ms:.1f} ms'
    assert not (tmp_path / 'cancelled-large.json').exists()
