"""Explicit local launch of the separate Shadow State application."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

_MONITOR_EXE_NAMES = ('shadowstate.exe', 'foundrymonitor.exe')


def monitor_command(*, executable=None, frozen=None):
    executable = Path(executable or sys.executable).resolve()
    frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    if frozen:
        for name in ('ShadowState', 'FoundryMonitor'):
            sibling = executable.parent.parent / name / f'{name}.exe'
            if sibling.is_file():
                return [str(sibling)]
        raise FileNotFoundError('Shadow State is a separate app. Install it beside Final Zero or choose its executable.')
    source = Path(__file__).resolve().parents[1] / 'foundry_monitor.py'
    if not source.is_file():
        raise FileNotFoundError('Shadow State is not available in this checkout.')
    pythonw = executable.with_name('pythonw.exe')
    return [str(pythonw if pythonw.is_file() else executable), str(source)]


def launch_monitor(focus_exe=None, *, selected_executable=None):
    if selected_executable:
        executable = Path(selected_executable).resolve(strict=True)
        if executable.name.casefold() not in _MONITOR_EXE_NAMES or not executable.is_file():
            raise ValueError('Choose the ShadowState.exe application.')
        command = [str(executable)]
    else:
        command = monitor_command()
    if focus_exe:
        target = Path(focus_exe)
        if not target.is_absolute():
            raise ValueError('A full executable path is required for process matching.')
        command += ['--focus-exe', str(target.resolve())]
    # The user requested an interactive native window. No shell or process-name
    # guessing, and no stdin/console inherited by the companion.
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, close_fds=True)
