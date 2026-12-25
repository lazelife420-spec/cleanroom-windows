"""Same-host read-only CPU comparison of an existing portable and source UI."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--portable', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a fresh output path.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.EnumWindows.restype = wintypes.BOOL
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.IsWindowVisible.restype = wintypes.BOOL
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    report = {'scope': 'Same-host 5-second warmup / 15-second visible Processes UI; isolated profiles; WM_CLOSE only to test-owned PID windows.', 'runs': []}
    for label, command in [('portable_0_2', [str(args.portable.resolve())]), ('source_0_3', [sys.executable, str(ROOT / 'foundry_monitor.py')])]:
        profile = Path(tempfile.mkdtemp(prefix='foundry-monitor-ab-'))
        env = dict(os.environ, LOCALAPPDATA=str(profile))
        for key in ('QT_QPA_PLATFORM', 'QT_SCALE_FACTOR', 'QT_SCREEN_SCALE_FACTORS'):
            env.pop(key, None)
        process = subprocess.Popen(command, cwd=ROOT, env=env)
        windows = []
        @callback_type
        def enumerate_owned(hwnd, unused):
            identifier = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(identifier))
            if identifier.value == process.pid and user.IsWindowVisible(hwnd):
                windows.append(hwnd)
            return True
        try:
            time.sleep(5)
            if process.poll() is not None:
                raise RuntimeError(f'{label} exited before measurement: {process.returncode}')
            user.EnumWindows(enumerate_owned, 0)
            if not windows:
                raise RuntimeError(f'{label} has no visible owned window.')
            measured = psutil.Process(process.pid)
            begin = measured.cpu_times()
            started = time.monotonic()
            rss = measured.memory_info().rss
            time.sleep(15)
            elapsed = time.monotonic() - started
            final = measured.cpu_times()
            cpu = ((final.user + final.system) - (begin.user + begin.system)) / elapsed * 100
            report['runs'].append({'label': label, 'pid': process.pid, 'seconds': elapsed,
                'cpu_one_core_percent': cpu, 'cpu_host_percent': cpu / (psutil.cpu_count() or 1),
                'rss_start_mib': rss / 2**20, 'rss_end_mib': measured.memory_info().rss / 2**20,
                'visible_owned_windows': len(windows), 'profile': str(profile)})
        finally:
            windows.clear()
            user.EnumWindows(enumerate_owned, 0)
            for hwnd in windows:
                user.PostMessageW(hwnd, 0x10, 0, 0)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
            if report['runs'] and report['runs'][-1]['label'] == label:
                report['runs'][-1]['exit_code'] = process.returncode
            args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0 if all(row['exit_code'] == 0 for row in report['runs']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
