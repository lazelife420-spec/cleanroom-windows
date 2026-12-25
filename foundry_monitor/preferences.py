"""Independent, bounded and atomic Foundry Monitor preferences."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from final_zero.tray_metrics import normalize_tray_settings
from foundry_monitor.profile import preference_path as profile_preference_path

MODES = ('cpu_ram', 'cpu', 'ram', 'disk', 'network', 'gpu', 'gpu_memory', 'logo')
MODE_NAMES = {'cpu_ram': 'CPU + memory', 'cpu': 'CPU', 'ram': 'Memory',
              'disk': 'Disk read / write', 'network': 'Network receive / send',
              'gpu': 'GPU busiest engine', 'gpu_memory': 'GPU memory percentage', 'logo': 'Custom artwork'}
HISTORY_OPTIONS = (30, 60, 120, 300, 600)


def preference_path():
    return profile_preference_path()


def normalize_icon(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    mode = raw.get('mode', 'cpu_ram')
    result = normalize_tray_settings(dict(raw, mode='cpu' if mode in ('gpu', 'gpu_memory') else mode))
    if mode in ('gpu', 'gpu_memory'):
        result['mode'] = mode
    target = raw.get('target', '')
    result['target'] = ''.join(c for c in target if c.isprintable())[:256] if isinstance(target, str) and mode in ('cpu', 'disk', 'network', 'gpu', 'gpu_memory') else ''
    return result


def normalize_preferences(raw=None):
    raw = raw if isinstance(raw, dict) else {}
    icons = raw.get('icons')
    icons = [normalize_icon(item) for item in icons[:6]] if isinstance(icons, list) else []
    if not icons:
        icons = [normalize_icon()]
    interval = normalize_tray_settings({'interval_ms': raw.get('interval_ms', 1000)})['interval_ms']
    history = raw.get('history_seconds', 120)
    if isinstance(history, bool) or history not in HISTORY_OPTIONS:
        history = 120
    for icon in icons:
        icon['interval_ms'] = interval
    alerts = raw.get('alerts') if isinstance(raw.get('alerts'), dict) else {}
    def integer(key, default, low, high):
        value = alerts.get(key, default)
        return max(low, min(high, value)) if isinstance(value, int) and not isinstance(value, bool) else default
    return {'schema': 1, 'tray_enabled': raw.get('tray_enabled', True) is True,
            'close_to_tray': raw.get('close_to_tray', False) is True,
            'interval_ms': interval, 'history_seconds': history, 'icons': icons,
            'alerts': {'enabled': alerts.get('enabled', False) is True and raw.get('tray_enabled', True) is True,
                'cpu_threshold': integer('cpu_threshold', 90, 10, 100),
                'ram_threshold': integer('ram_threshold', 90, 10, 100),
                'duration_seconds': integer('duration_seconds', 10, 5, 120),
                'cooldown_seconds': integer('cooldown_seconds', 300, 60, 3600)}}


def load_preferences(path=None):
    path = Path(path or preference_path())
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError('Preferences exceed the size limit.')
        return normalize_preferences(json.loads(path.read_text(encoding='utf-8'))), ''
    except FileNotFoundError:
        return normalize_preferences(), ''
    except (OSError, ValueError, TypeError) as error:
        return normalize_preferences(), f'Preferences could not be loaded; defaults are active. {error}'


def save_preferences(raw, path=None):
    path = Path(path or preference_path())
    settings = normalize_preferences(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix=path.name + '.',
                                         suffix='.tmp', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(settings, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return settings
