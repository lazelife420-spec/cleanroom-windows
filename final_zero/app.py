"""Qt startup and command-line compatibility, with no Tk dependency."""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

import brand


def create_demo_workspace():
    """Real, disposable files for trying every archive/restore control safely."""
    root = Path(tempfile.mkdtemp(prefix='final-zero-qt-demo-'))
    scan = root / 'Downloads'
    scan.mkdir()
    for name, size in (('old-setup.zip', 320_000), ('unfinished-download.crdownload', 180_000),
                       ('old-cache.tmp', 0), ('notes-to-keep.txt', 140)):
        path = scan / name
        path.write_bytes(b'x' * size)
        when = time.time() - (60 if name != 'notes-to-keep.txt' else 1) * 86400
        os.utime(path, (when, when))
    import yaml
    config = root / 'config.yaml'
    config.write_text(yaml.safe_dump({'paths': [str(scan)], 'archive_dir': str(root / 'Archive'),
        'log_file': str(root / 'cleanup_log.json'), 'age_days': {'temp': 7, 'installers': 30},
        'extensions_archive': ['.zip', '.msi', '.exe'], 'size_threshold_mb': 100,
        'exclude_patterns': [], 'whitelist': [], 'telemetry': {'enabled': False}}), encoding='utf-8')
    return root, config


def _main(argv=None):
    parser = argparse.ArgumentParser(description='Final Zero native Qt desktop')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--demo', action='store_true', help='Use disposable sample files in a temporary workspace')
    parser.add_argument('--smoke-test', type=Path, metavar='REPORT',
                        help='Verify the native GUI against temporary files and write a new JSON report')
    parser.add_argument('--windows-system-acceptance', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--windows-program-acceptance', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--program-job-monitor', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--unregister-installation', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--headless-clean', action='store_true')
    parser.add_argument('--dedupe', action='store_true')
    parser.add_argument('--open-receipt', type=Path)
    parser.add_argument('--open-tab', choices=['archive', 'restore', 'settings'])
    parser.add_argument('--shell-archive', type=Path)
    parser.add_argument('--shell-delete-archive', type=Path)
    parser.add_argument('--tab', choices=['home', 'cleaner', 'archive', 'activity', 'startup', 'programs', 'registry', 'schedule', 'settings'])
    args = parser.parse_args(argv)
    if args.program_job_monitor:
        from final_zero.program_queue import run_job_monitor
        return run_job_monitor(args.program_job_monitor)
    if args.windows_system_acceptance:
        from final_zero.windows_acceptance import run_system_acceptance
        return run_system_acceptance(args.windows_system_acceptance)
    if args.windows_program_acceptance:
        from final_zero.windows_program_acceptance import run_program_acceptance
        return run_program_acceptance(args.windows_program_acceptance)
    if args.unregister_installation:
        import json
        from final_zero.installation_cleanup import remove_installation_integrations
        result = remove_installation_integrations()
        log = brand.local_appdata() / brand.DATA_DIR_NAME / 'uninstall-integrations.json'
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps(result, indent=2), encoding='utf-8')
        return 0 if result['ok'] else 1
    if args.smoke_test:
        if args.smoke_test.exists() or args.headless_clean:
            parser.error('--smoke-test requires a new report path and cannot be combined with --headless-clean.')
        args.demo = True
    if args.demo:
        if args.config or args.shell_archive or args.shell_delete_archive or args.open_receipt:
            parser.error('--demo supplies its own temporary workspace; it cannot be combined with external paths.')
        root, args.config = create_demo_workspace()
        os.environ['LOCALAPPDATA'] = str(root / 'Profile')
        brand._migrated = False
    if args.headless_clean:
        import main as engine
        return engine.run_headless(args.config, dedupe=args.dedupe)
    if args.shell_archive or args.shell_delete_archive:
        import shell_actions
        if args.shell_archive:
            return shell_actions.shell_archive_cli([str(args.shell_archive)], config_path=args.config)
        return shell_actions.shell_delete_archive_cli([str(args.shell_delete_archive)], config_path=args.config)
    if args.open_tab:
        args.tab = 'archive' if args.open_tab == 'restore' else args.open_tab
    from PySide6.QtCore import QLockFile, QTimer
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from final_zero.widgets import apply_theme

    app = QApplication([sys.argv[0]])
    app.setApplicationName(brand.APP_DISPLAY)
    app.setOrganizationName(brand.PROOF_FOUNDRY_NAME)
    apply_theme(app)
    if args.open_receipt:
        import receipts
        if not args.open_receipt.is_file():
            return 1
        if not receipts.is_receipt_path(args.open_receipt):
            return 2
        from receipt_desktop.viewer import ReceiptViewerApp
        dialog = ReceiptViewerApp(str(args.open_receipt))
        dialog.show()
        return app.exec()

    try:
        data = brand.user_data_dir()
    except Exception as error:
        logging.exception('Final Zero could not open its local data')
        QMessageBox.critical(None, 'Final Zero could not open local data',
                             f'Final Zero could not finish opening its local data folder.\n\n{error}')
        return 1
    from final_zero.activation import ActivationInbox, TABS, forward_activation, instance_identity
    from final_zero.service import FinalZeroService
    import main as engine

    lock_path, server_name = instance_identity(data, args.config or engine.DEFAULT_CONFIG, engine.DEFAULT_CONFIG)
    lock = QLockFile(str(lock_path))
    if not lock.tryLock(150):
        if forward_activation(server_name, args.tab):
            return 0
        QMessageBox.information(None, 'Final Zero is already running', 'Open the existing Final Zero window to continue.')
        return 1
    logging.basicConfig(filename=str(data / 'qt-desktop.log'), encoding='utf-8',
                        level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    from final_zero.window import FinalZeroWindow

    try:
        if args.smoke_test:
            from final_zero.qa import SmokeService
            service = SmokeService(args.config, root)
        else:
            service = FinalZeroService(args.config, sandbox_root=root if args.demo else None)
        window = FinalZeroWindow(service,
                                 auto_load=not bool(args.smoke_test))
    except Exception as error:
        logging.exception('Final Zero could not start')
        QMessageBox.critical(None, 'Final Zero could not start', str(error))
        return 1
    if args.demo:
        window.set_demo_mode()
        window.statusBar().showMessage('Demo workspace: scans, archives, and restores use temporary sample files.')
    app.setQuitOnLastWindowClosed(False)
    window.finished.connect(app.quit)
    server = QLocalServer(app)
    QLocalServer.removeServer(server_name)
    server.listen(server_name)

    def activate(tab):
        if tab is not None:
            window.navigate(TABS.index(tab))
        window.showNormal()
        window.raise_()
        window.activateWindow()

    _inbox = ActivationInbox(server, activate)
    timer = QTimer(app)
    timer.timeout.connect(lambda: None)
    timer.start(250)
    signal.signal(signal.SIGINT, lambda *_: window.close())
    signal.signal(signal.SIGTERM, lambda *_: window.close())
    window.show()
    if args.smoke_test:
        from final_zero.smoke import run_packaged_smoke
        QTimer.singleShot(0, lambda: run_packaged_smoke(app, window, root, args.smoke_test))
    if args.tab is not None and args.tab != 'home':
        QTimer.singleShot(200, lambda: window.navigate(TABS.index(args.tab)))
    return app.exec()


def main(argv=None):
    from final_zero.install_guard import InstallationGuard
    guard = InstallationGuard()
    try:
        guard.acquire()
    except OSError as error:
        message = f'Final Zero could not protect this session from an installer update.\n\n{error}'
        logging.error(message)
        if sys.platform == 'win32' and getattr(sys, 'frozen', False):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'Final Zero could not start', 0x10)
        return 1
    try:
        return _main(argv)
    finally:
        guard.close()
