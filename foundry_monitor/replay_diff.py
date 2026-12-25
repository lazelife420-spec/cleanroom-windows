"""State Diff comparison and canonical process-generation matching for Shadow State."""
from __future__ import annotations

from dataclasses import dataclass

from foundry_monitor.replay import _identity, _number, validate_incident


@dataclass(frozen=True)
class ProcessGenerationKey:
    """Canonical process generation identifier across live UI and replay frames."""

    key: str
    quality: str
    pid: int

    @classmethod
    def from_row(cls, row: dict, frame_id: str = 'live') -> 'ProcessGenerationKey':
        pid = int(row['pid'])
        key, quality = _identity({'pid': pid, 'native_created': row.get('native_created'),
                                  'created': row.get('created')}, frame_id)
        return cls(key=key, quality=quality, pid=pid)

    @property
    def is_known(self) -> bool:
        return self.quality in ('native', 'created')

    def matches(self, other: 'ProcessGenerationKey') -> bool:
        if not self.is_known or not other.is_known:
            return False
        return self.key == other.key


PROCESS_DIFF_METRICS = ('cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles')
RATE_QUALITY_METRICS = frozenset(('cpu_percent', 'read_bps', 'write_bps'))
SYSTEM_DIFF_METRICS = (
    'cpu_percent', 'ram_percent', 'ram_used', 'ram_total',
    'disk_read_bps', 'disk_write_bps', 'net_recv_bps', 'net_sent_bps',
    'gpu_percent', 'gpu_memory_percent',
)


def _metric_delta(before_row: dict, after_row: dict, metric: str):
    """Return (delta, quality) obeying missing/baseline/reset uncertainty rules."""
    before_val = before_row.get(metric)
    after_val = after_row.get(metric)
    if metric in RATE_QUALITY_METRICS:
        qb = (before_row.get('rate_quality') or {}).get(metric, 'unavailable')
        qa = (after_row.get('rate_quality') or {}).get(metric, 'unavailable')
        if qb != 'ok' or qa != 'ok':
            return None, qa if qa != 'ok' else qb
    if before_val is None or after_val is None:
        return None, 'unavailable'
    if _number(before_val) is None or _number(after_val) is None:
        return None, 'unavailable'
    return after_val - before_val, 'ok'


def diff_process_frames(frame_a: dict, frame_b: dict) -> dict:
    """Compare two validated process frames without fabricating lifecycle or zero deltas."""
    if frame_a['stream'] != 'process' or frame_b['stream'] != 'process':
        raise ValueError('Process State Diff requires two process frames.')
    if frame_b['sampled_at'] < frame_a['sampled_at']:
        frame_a, frame_b = frame_b, frame_a

    status_a, status_b = frame_a['status'], frame_b['status']
    limitations = []
    comparable = status_a in ('ok', 'partial') and status_b in ('ok', 'partial')
    if not comparable:
        limitations.append('At least one selected process snapshot is unavailable or represents a collection gap.')
        return {
            'comparable': False,
            'lifecycle_comparable': False,
            'frame_a_id': frame_a['id'],
            'frame_b_id': frame_b['id'],
            'elapsed_seconds': round(frame_b['sampled_at'] - frame_a['sampled_at'], 6),
            'spawned': [],
            'exited': [],
            'pid_reused': [],
            'changed': [],
            'unchanged_count': 0,
            'limitations': limitations,
        }

    rows_a = frame_a['data'].get('rows', [])
    rows_b = frame_b['data'].get('rows', [])
    by_id_a = {ProcessGenerationKey.from_row(r, frame_a['id']).key: r for r in rows_a}
    by_id_b = {ProcessGenerationKey.from_row(r, frame_b['id']).key: r for r in rows_b}
    by_pid_a: dict[int, list[dict]] = {}
    by_pid_b: dict[int, list[dict]] = {}
    for r in rows_a:
        by_pid_a.setdefault(r['pid'], []).append(r)
    for r in rows_b:
        by_pid_b.setdefault(r['pid'], []).append(r)

    complete_pair = bool(frame_a.get('complete', False) and frame_b.get('complete', False)
                         and frame_a.get('source') == frame_b.get('source'))
    if not complete_pair:
        limitations.append('Partial snapshots or provider transitions limit definitive process spawn/exit inference.')

    def _pid_has_unknown(rows):
        return any(r.get('identity_quality') == 'unknown' for r in rows)

    spawned, exited, pid_reused, changed = [], [], [], []
    unchanged_count = 0

    for identity, row_a in by_id_a.items():
        if identity in by_id_b:
            row_b = by_id_b[identity]
            deltas = {}
            qualities = {}
            any_nonzero = False
            for metric in PROCESS_DIFF_METRICS:
                delta, quality = _metric_delta(row_a, row_b, metric)
                deltas[metric] = delta
                qualities[metric] = quality
                if delta not in (None, 0):
                    any_nonzero = True
            entry = {
                'identity': identity,
                'pid': row_b['pid'],
                'name': row_b['name'],
                'before': {m: row_a.get(m) for m in PROCESS_DIFF_METRICS},
                'after': {m: row_b.get(m) for m in PROCESS_DIFF_METRICS},
                'deltas': deltas,
                'quality': qualities,
            }
            if any_nonzero or any(q != 'ok' for q in qualities.values()):
                changed.append(entry)
            else:
                unchanged_count += 1
        elif row_a.get('identity_quality') != 'unknown' and not _pid_has_unknown(by_pid_b.get(row_a['pid'], [])):
            if any(ProcessGenerationKey.from_row(rb, frame_b['id']).key not in by_id_a
                   and rb.get('identity_quality') != 'unknown'
                   for rb in by_pid_b.get(row_a['pid'], [])):
                for rb in by_pid_b.get(row_a['pid'], []):
                    rb_key = ProcessGenerationKey.from_row(rb, frame_b['id']).key
                    if rb_key not in by_id_a and rb.get('identity_quality') != 'unknown':
                        pid_reused.append({
                            'pid': row_a['pid'],
                            'previous_identity': identity,
                            'previous_name': row_a['name'],
                            'new_identity': rb_key,
                            'new_name': rb['name'],
                        })
            elif complete_pair:
                exited.append({
                    'identity': identity,
                    'pid': row_a['pid'],
                    'name': row_a['name'],
                    'last_rss': row_a.get('rss'),
                    'last_cpu_percent': row_a.get('cpu_percent'),
                })

    if complete_pair:
        for identity, row_b in by_id_b.items():
            if identity not in by_id_a and row_b.get('identity_quality') != 'unknown':
                pid = row_b['pid']
                if _pid_has_unknown(by_pid_a.get(pid, [])):
                    continue
                if any(ra.get('identity_quality') != 'unknown' for ra in by_pid_a.get(pid, [])):
                    # Already reported under pid_reused when known prior generation existed cleanly.
                    if any(item['new_identity'] == identity for item in pid_reused):
                        continue
                spawned.append({
                    'identity': identity,
                    'pid': pid,
                    'name': row_b['name'],
                    'rss': row_b.get('rss'),
                    'cpu_percent': row_b.get('cpu_percent'),
                })

    changed.sort(key=lambda item: (-abs(item['deltas']['cpu_percent'] or 0.0),
                                    -abs(item['deltas']['rss'] or 0), item['pid']))
    spawned.sort(key=lambda item: (-(item['rss'] or 0), item['pid']))
    exited.sort(key=lambda item: item['pid'])
    pid_reused.sort(key=lambda item: item['pid'])

    return {
        'comparable': True,
        'lifecycle_comparable': complete_pair,
        'frame_a_id': frame_a['id'],
        'frame_b_id': frame_b['id'],
        'elapsed_seconds': round(frame_b['sampled_at'] - frame_a['sampled_at'], 6),
        'spawned': spawned,
        'exited': exited,
        'pid_reused': pid_reused,
        'changed': changed,
        'unchanged_count': unchanged_count,
        'limitations': limitations,
    }


def _nearest_system_frame(frames: list[dict], target_sampled_at: float, max_skew: float = 3.0) -> dict | None:
    best = None
    best_dist = max_skew
    for frame in frames:
        if frame['stream'] != 'system':
            continue
        dist = abs(frame['sampled_at'] - target_sampled_at)
        if dist <= best_dist:
            best_dist = dist
            best = frame
    return best


def diff_system_frames(sys_a: dict | None, sys_b: dict | None) -> dict | None:
    """Compare two aligned system snapshots, keeping unavailable/gap metrics explicit."""
    if sys_a is None or sys_b is None:
        return None
    if sys_a['status'] in ('gap', 'error', 'unavailable') or sys_b['status'] in ('gap', 'error', 'unavailable'):
        return {'comparable': False, 'frame_a_id': sys_a['id'], 'frame_b_id': sys_b['id'], 'metrics': {}}
    qa, qb = sys_a['data'].get('quality', {}), sys_b['data'].get('quality', {})
    metrics = {}
    for field in SYSTEM_DIFF_METRICS:
        va, vb = sys_a['data'].get(field), sys_b['data'].get(field)
        sa, sb = qa.get(field, 'unavailable'), qb.get(field, 'unavailable')
        if sa != 'ok' or sb != 'ok' or va is None or vb is None:
            metrics[field] = {'before': va, 'after': vb, 'delta': None,
                              'quality': sb if sb != 'ok' else sa}
        else:
            metrics[field] = {'before': va, 'after': vb, 'delta': vb - va, 'quality': 'ok'}
    return {'comparable': True, 'frame_a_id': sys_a['id'], 'frame_b_id': sys_b['id'], 'metrics': metrics}


def diff_incident(payload: dict, frame_a_id: str, frame_b_id: str, *, validated: bool = False, cancel=None) -> dict:
    """Compare two process (or aligned) frames from a replay incident."""
    checked = payload if validated else validate_incident(payload, cancel=cancel)
    frames = checked['frames']
    by_id = {f['id']: f for f in frames}
    if frame_a_id not in by_id or frame_b_id not in by_id:
        raise ValueError('One or both selected comparison frames are no longer retained.')
    fa, fb = by_id[frame_a_id], by_id[frame_b_id]
    if fa['sampled_at'] > fb['sampled_at']:
        fa, fb = fb, fa
    process_frames = [f for f in frames if f['stream'] == 'process']
    if fa['stream'] != 'process':
        fa = min((f for f in process_frames), key=lambda f: abs(f['sampled_at'] - fa['sampled_at']), default=None)
    if fb['stream'] != 'process':
        fb = min((f for f in process_frames), key=lambda f: abs(f['sampled_at'] - fb['sampled_at']), default=None)
    if fa is None or fb is None:
        raise ValueError('State Diff requires retained process snapshots.')
    proc_diff = diff_process_frames(fa, fb)
    sys_a = _nearest_system_frame(frames, fa['sampled_at'])
    sys_b = _nearest_system_frame(frames, fb['sampled_at'])
    proc_diff['system'] = diff_system_frames(sys_a, sys_b)
    return proc_diff
