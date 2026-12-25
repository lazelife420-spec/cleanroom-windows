"""Windowed machine jobs must refuse promptly, without a bootloader error dialog."""
from pathlib import Path
import subprocess
import sys

import pytest

from foundry_monitor import app, acceptance_guard


GUEST_OPTIONS = ('--windows-monitor-system-acceptance', '--windows-monitor-dump-acceptance',
                 '--windows-monitor-handle-acceptance', '--windows-monitor-runtime-acceptance')


@pytest.mark.parametrize('option', GUEST_OPTIONS)
@pytest.mark.parametrize('stderr_available', [True, False])
def test_actual_acceptance_dispatch_refuses_before_work_with_or_without_stderr(tmp_path, monkeypatch, option, stderr_available):
    """Exercise each real entry point, retaining its guard-before-work boundary."""
    import io
    calls = []
    def refuse(path):
        calls.append(path)
        raise PermissionError('Prepared disposable guest required')
    monkeypatch.setattr(acceptance_guard, 'sandbox_manifest', refuse)
    diagnostic = io.StringIO() if stderr_available else None
    monkeypatch.setattr(sys, 'stderr', diagnostic)
    report = tmp_path / 'never-created.json'
    assert app.main([option, str(report)]) == 1
    assert calls == [report] and not list(tmp_path.iterdir())
    if diagnostic is not None:
        assert 'PermissionError: Prepared disposable guest required' in diagnostic.getvalue()
        assert 'Traceback' not in diagnostic.getvalue()


@pytest.mark.parametrize('options', [
    ['--acceptance-service', 'not-an-owned-fixture'],
    ['--handle-query-helper', 'not-a-private-request.json'],
    ['--handle-fixture', 'not-a-private-fixture.json'],
    ['--update-query-helper', 'not-a-private-request.json'],
])
def test_internal_fixture_and_helper_refusals_are_noninteractive(options, monkeypatch):
    monkeypatch.setattr(sys, 'stderr', None)
    assert app.main(options) == 1


def test_noninteractive_install_guard_failure_does_not_open_message_box(monkeypatch):
    from final_zero import install_guard
    closed = []
    class Guard:
        def __init__(self, **_):
            pass
        def acquire(self):
            raise OSError('Guard unavailable')
        def close(self):
            closed.append(True)
    monkeypatch.setattr(install_guard, 'InstallationGuard', Guard)
    monkeypatch.setattr(sys, 'stderr', None)
    if sys.platform == 'win32':
        import ctypes
        monkeypatch.setattr(ctypes.windll.user32, 'MessageBoxW', lambda *_: pytest.fail('Machine jobs cannot open dialogs'))
    assert app.main(['--windows-monitor-handle-acceptance=unused.json']) == 1
    assert closed == [True]


def test_regular_gui_install_guard_failure_remains_visible(monkeypatch):
    if sys.platform != 'win32':
        pytest.skip('Windows startup error dialog')
    import ctypes
    from final_zero import install_guard
    shown = []
    class Guard:
        def __init__(self, **_):
            pass
        def acquire(self):
            raise OSError('GUI startup failure')
        def close(self):
            pass
    monkeypatch.setattr(install_guard, 'InstallationGuard', Guard)
    monkeypatch.setattr(ctypes.windll.user32, 'MessageBoxW', lambda *args: shown.append(args))
    assert app.main([]) == 1
    assert len(shown) == 1 and shown[0][1] == 'GUI startup failure'


def test_cli_error_with_detached_pipe_is_bounded_and_preserves_failure(monkeypatch):
    class Detached:
        def write(self, message):
            assert len(message) < 1100 and message.count('\n') == 1
            raise OSError('Detached pipe')
    def fail(_):
        raise RuntimeError(('Bad input\n' * 1000))
    monkeypatch.setattr(app, '_main', fail)
    monkeypatch.setattr(sys, 'stderr', Detached())
    assert app.main(['--acceptance-service', 'unused']) == 1
    with pytest.raises(RuntimeError):
        app.main([])  # This CLI boundary must not silently swallow GUI defects.


def test_success_and_deliberate_nonzero_machine_exit_codes_are_preserved(monkeypatch):
    monkeypatch.setattr(app, '_main', lambda _: 87)
    assert app.main(['--dump-helper', '1', '2', '3', '4', '5']) == 87
    monkeypatch.setattr(app, '_main', lambda _: 0)
    assert app.main(['--acceptance-child']) == 0


@pytest.mark.parametrize('option', GUEST_OPTIONS + ('--acceptance-service',))
def test_real_cli_guest_refusals_exit_without_traceback_or_report(tmp_path, option):
    """Actual host guard refuses; no fixture/query/mutation can run on this host."""
    root = Path(__file__).resolve().parents[1]
    destination = tmp_path / 'refused.json'
    value = 'not-an-owned-fixture' if option == '--acceptance-service' else str(destination)
    result = subprocess.run([sys.executable, str(root / 'foundry_monitor.py'), option, value],
        cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=8,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert result.returncode == 1 and not destination.exists()
    assert 'PermissionError' in result.stderr and 'Traceback' not in result.stderr


def test_real_windowed_python_refusal_exits_without_console_or_user_interaction(tmp_path):
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    if sys.platform != 'win32' or not pythonw.is_file():
        pytest.skip('Windowed Python is unavailable')
    root = Path(__file__).resolve().parents[1]
    report = tmp_path / 'never-created.json'
    # pythonw sets sys.stderr to None, reproducing the windowed build's missing
    # console. A real unhandled refusal would not return cleanly from main().
    script = "import sys; from foundry_monitor.app import main; sys.stderr=None; raise SystemExit(main(['--windows-monitor-system-acceptance',sys.argv[1]]))"
    result = subprocess.run([str(pythonw), '-c', script, str(report)], cwd=root,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 1 and not report.exists()
