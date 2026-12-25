"""Standalone entry point; Final Zero and Monitor remain separate processes."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import tempfile
import time


# These entry points are owned machine-to-machine jobs. An unhandled exception
# in a windowed PyInstaller executable opens a blocking error dialog; callers
# need a bounded failure exit instead. The acceptance functions retain all of
# their own identity/guest guards and remain directly testable.
NONINTERACTIVE_OPTIONS = frozenset({
    '--smoke-test', '--windows-monitor-system-acceptance',
    '--windows-monitor-dump-acceptance', '--windows-monitor-handle-acceptance',
    '--windows-monitor-runtime-acceptance', '--acceptance-service',
    '--acceptance-child', '--update-query-helper', '--handle-query-helper',
    '--handle-fixture', '--dump-helper',
    '--state-replay-test', '--state-replay-recovery-test', '--state-replay-plain-qt', '--replay-fixture-child',
})


def _command_failure(error):
    """Windowed builds may have no stderr; diagnostics must never open a UI."""
    stream = sys.stderr
    if stream is not None:
        try:
            reason = ' '.join(str(error).splitlines())[:1000]
            stream.write(f'Shadow State: {type(error).__name__}: {reason}\n')
            stream.flush()
        except Exception:
            # A detached/closed pipe must not replace the original CLI failure
            # with another unhandled exception in the windowed bootloader.
            pass
    return 1


def _main(argv=None):
    parser = argparse.ArgumentParser(description='Shadow State: Windows Process & System Inspector')
    parser.add_argument('--focus-exe', type=Path)
    parser.add_argument('--smoke-test', type=Path, metavar='REPORT')
    parser.add_argument('--state-replay-test', type=Path, metavar='REPORT', help=argparse.SUPPRESS)
    parser.add_argument('--state-replay-recovery-test', nargs=2, metavar=('MODE', 'REPORT'), help=argparse.SUPPRESS)
    parser.add_argument('--state-replay-plain-qt', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--replay-fixture-child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--windows-monitor-system-acceptance', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--acceptance-service', help=argparse.SUPPRESS)
    parser.add_argument('--update-query-helper', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--handle-query-helper', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--handle-fixture', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--dump-helper', nargs=5, help=argparse.SUPPRESS)
    parser.add_argument('--windows-monitor-dump-acceptance', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--windows-monitor-handle-acceptance', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--windows-monitor-runtime-acceptance', type=Path, help=argparse.SUPPRESS)
    # The packaged smoke child is a separate inert copy of this executable. It
    # never loads Qt or enumerates processes, and the parent terminates only it.
    parser.add_argument('--acceptance-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.state_replay_plain_qt and not args.state_replay_recovery_test:
        parser.error('--state-replay-plain-qt is valid only with recovery qualification.')
    if args.state_replay_recovery_test:
        mode, report = args.state_replay_recovery_test
        if mode not in ('maximum', 'soak'):
            parser.error('Recovery acceptance mode must be maximum or soak.')
        from foundry_monitor.replay_recovery_qa import run
        return run(mode, Path(report), plain_qt=args.state_replay_plain_qt)
    if args.replay_fixture_child:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            sum(index * index for index in range(10000))
            time.sleep(.01)
        return 0
    if args.state_replay_test:
        from foundry_monitor.replay_qa import run
        return run(args.state_replay_test)
    if args.update_query_helper:
        from foundry_monitor.updates import helper_main
        return helper_main(args.update_query_helper)
    if args.handle_query_helper:
        from foundry_monitor.handles import helper_main
        return helper_main(args.handle_query_helper)
    if args.handle_fixture:
        from foundry_monitor.handles import fixture_main
        return fixture_main(args.handle_fixture)
    if args.dump_helper:
        from foundry_monitor.dumps import dump_helper_main
        return dump_helper_main(args.dump_helper)
    if args.windows_monitor_dump_acceptance:
        from foundry_monitor.dumps import run_dump_acceptance
        return run_dump_acceptance(args.windows_monitor_dump_acceptance)
    if args.windows_monitor_handle_acceptance:
        from foundry_monitor.handles import run_handle_acceptance
        return run_handle_acceptance(args.windows_monitor_handle_acceptance)
    if args.windows_monitor_runtime_acceptance:
        from foundry_monitor.runtime_gate import run_runtime_acceptance
        return run_runtime_acceptance(args.windows_monitor_runtime_acceptance)
    if args.windows_monitor_system_acceptance:
        from foundry_monitor.system_acceptance import run_system_acceptance
        return run_system_acceptance(args.windows_monitor_system_acceptance)
    if args.acceptance_service:
        from foundry_monitor.system_acceptance import service_fixture_main
        return service_fixture_main(args.acceptance_service)
    if args.acceptance_child:
        time.sleep(60)
        return 0
    if args.focus_exe and not args.focus_exe.is_absolute():
        parser.error('--focus-exe must be an absolute executable path.')
    if args.smoke_test and args.smoke_test.exists():
        parser.error('--smoke-test requires a new report path.')
    if args.smoke_test:
        isolated = Path(tempfile.mkdtemp(prefix='foundry-monitor-smoke-'))
        os.environ['LOCALAPPDATA'] = str(isolated / 'Profile')
    from PySide6.QtWidgets import QApplication
    from final_zero.widgets import apply_theme
    from foundry_monitor.window import MonitorWindow
    app = QApplication([sys.argv[0]])
    if args.smoke_test:
        # Acceptance owns the final exit code after asynchronous journal/helper
        # cleanup. Last-window-close must not quit early with an implicit zero.
        app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('Shadow State')
    app.setOrganizationName('The Proof Foundry')
    apply_theme(app)
    window = MonitorWindow(focus_exe=args.focus_exe)
    window.show()
    if args.smoke_test:
        from foundry_monitor.qa import MonitorAcceptance
        window._acceptance = MonitorAcceptance(app, window, args.smoke_test, isolated)
    return app.exec()


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    noninteractive = any(str(argument).partition('=')[0] in NONINTERACTIVE_OPTIONS for argument in arguments)
    from final_zero.install_guard import InstallationGuard
    guard = InstallationGuard(names=('ShadowState.Desktop', r'Global\ShadowState.Desktop', 'FoundryMonitor.Desktop', r'Global\FoundryMonitor.Desktop'))
    try:
        try:
            guard.acquire()
        except OSError as error:
            if noninteractive:
                return _command_failure(error)
            if sys.platform == 'win32':
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, str(error), 'Shadow State could not start', 0x10)
            return 1
        try:
            return _main(arguments)
        except Exception as error:
            if noninteractive:
                return _command_failure(error)
            raise
    finally:
        guard.close()
