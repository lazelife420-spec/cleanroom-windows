"""Regression test that runs scripts/ui_merge_gates.py as a subprocess."""
# ruff: noqa: E402
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _display_available():
    try:
        import tkinter as tk

        root = tk.Tk()
        root.destroy()
        return True
    except Exception:
        return False


_skip = pytest.mark.skipif(
    os.environ.get('GITHUB_ACTIONS') == 'true' or not _display_available(),
    reason='UI merge gates run locally with a display; CI uses screenshot capture gate',
)


EXPECTED_GEOMETRIES = (
    '1080x700-default',
    '1050x680',
    '920x580-min',
    '1920x1080-ultrawide',
)


@_skip
def test_ui_merge_gates_exits_zero():
    root = Path(__file__).resolve().parents[1]
    script = root / 'scripts' / 'ui_merge_gates.py'
    env = os.environ.copy()
    env['CLEANROOM_DISABLE_ANIMATIONS'] = '1'
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 0, (
        f'ui_merge_gates.py exited {result.returncode}:\n'
        f'stdout:\n{result.stdout}\nstderr:\n{result.stderr}'
    )

    for label in EXPECTED_GEOMETRIES:
        assert f'Layout gate passed at {label}' in combined, (
            f'Scenario marker for {label!r} not found:\n{combined}'
        )

    # Each geometry must report success exactly once.
    for label in EXPECTED_GEOMETRIES:
        assert combined.count(f'Layout gate passed at {label}') == 1, (
            f'Scenario {label!r} reported success other than once:\n{combined}'
        )

    assert 'Scaling gate PASSED (4/4 geometries' in combined, (
        f'Deterministic summary not found:\n{combined}'
    )

    forbidden = ['FAIL', 'Traceback', 'AttributeError', 'TclError', 'timeout']
    for marker in forbidden:
        assert marker not in combined, (
            f'Forbidden marker {marker!r} found in output:\n{combined}'
        )
