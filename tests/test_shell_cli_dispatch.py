"""CLI argv parsing for the new shell context menu entry points."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _gui():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui
    return gui


def test_parse_startup_argv_shell_force_delete():
    gui = _gui()
    args = gui._parse_startup_argv(['--shell-force-delete', r'C:\Users\me\stuck.txt'])
    assert args.shell_force_delete == r'C:\Users\me\stuck.txt'
    assert args.open_uninstaller is None


def test_parse_startup_argv_open_uninstaller():
    gui = _gui()
    args = gui._parse_startup_argv(['--open-uninstaller', r'C:\Program Files\Widget\widget.exe'])
    assert args.open_uninstaller == r'C:\Program Files\Widget\widget.exe'
    assert args.shell_force_delete is None


def test_parse_startup_argv_defaults_are_none():
    gui = _gui()
    args = gui._parse_startup_argv([])
    assert args.shell_force_delete is None
    assert args.open_uninstaller is None
