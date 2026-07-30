"""Scan lifecycle — cancel token, progress, and UI guards."""
import threading
import time
from pathlib import Path


def _import_main():
    import sys
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import main as m
    return m


def test_scan_candidates_cancel_returns_partial(tmp_path):
    m = _import_main()
    root = tmp_path / 'scanroot'
    root.mkdir()
    for i in range(20):
        (root / f'file{i}.txt').write_text('x')
    cancel = threading.Event()
    progress = []

    def work():
        time.sleep(0.01)
        cancel.set()

    t = threading.Thread(target=work, daemon=True)
    t.start()
    cfg = {
        'paths': [str(root)],
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.txt'],
        'exclude_patterns': [],
        'whitelist': [],
    }
    items = m.scan_candidates(cfg, cancel_check=cancel.is_set, on_progress=progress.append)
    t.join(timeout=2)
    assert cancel.is_set()
    assert isinstance(items, list)
    assert progress
    assert progress[-1].get('completed') is True


def test_scan_candidates_skip_folder_check(tmp_path):
    m = _import_main()
    root = tmp_path / 'scanroot'
    root.mkdir()
    skip_dir = root / 'heavy'
    skip_dir.mkdir()
    light = root / 'light.txt'
    light.write_text('x')
    for i in range(5):
        (skip_dir / f'big{i}.txt').write_text('y' * 20)
    skipped = []

    def skip_check(folder):
        if 'heavy' in folder.replace('\\', '/'):
            skipped.append(folder)
            return True
        return False

    cfg = {
        'paths': [str(root)],
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.txt'],
        'exclude_patterns': [],
        'whitelist': [],
    }
    items = m.scan_candidates(cfg, skip_folder_check=skip_check)
    paths = {Path(i['path']).name for i in items}
    assert 'light.txt' in paths
    assert not any(p.startswith('big') for p in paths)
    assert skipped


def test_scan_candidates_skips_archive_dir(tmp_path):
    m = _import_main()
    archive = tmp_path / 'archive'
    archive.mkdir()
    kept = tmp_path / 'downloads'
    kept.mkdir()
    old = kept / 'old.txt'
    old.write_text('old')
    cfg = {
        'paths': [str(kept), str(archive)],
        'archive_dir': str(archive),
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.txt'],
        'exclude_patterns': [],
        'whitelist': [],
    }
    items = m.scan_candidates(cfg)
    paths = {Path(i['path']).name for i in items}
    assert 'old.txt' in paths


def test_refresh_cleanup_ignores_duplicate_start():
    import startup_manager_gui as gui

    class App:
        _cleaner_loading = False
        _scan_worker_id = 0
        _scan_cancel_event = None
        _scan_progress = {}
        _scan_diag = {}
        _scan_stopped = False
        _cleaner_error = ''
        tb_preview = type('B', (), {'configure': lambda *a, **k: None})()
        tb_apply = type('B', (), {'configure': lambda *a, **k: None})()
        cleanup_progress = type('P', (), {
            'pack': lambda *a, **k: None,
            'start': lambda *a, **k: None,
            'stop': lambda *a, **k: None,
            'pack_forget': lambda *a, **k: None,
        })()

        def _load_cleanup_config(self):
            return {'paths': []}

        def _sync_cleaner_state(self):
            pass

        def _sync_home_state(self, **kw):
            pass

        def _schedule_scan_progress_tick(self):
            pass

        def _run_bg(self, work, done):
            self._bg_calls = getattr(self, '_bg_calls', 0) + 1

    app = App()
    gui.StartupManagerGUI.refresh_cleanup(app)
    app._cleaner_loading = True
    gui.StartupManagerGUI.refresh_cleanup(app)
    assert app._bg_calls == 1


class _FinishWorkerStub:
    """Minimal app double exercising StartupManagerGUI._finish_scan_worker
    directly, mirroring the pattern in test_refresh_cleanup_ignores_duplicate_start.
    """

    def __init__(self):
        self._cleaner_loading = True
        self._scan_progress_job = None
        self._scan_diag = {}
        self._scan_stopped = False
        self._scan_limit_reached = False
        self._cleaner_error = ''
        self._scan_session_done = False
        self.cleanup_items = []
        self.cleanup_selected = set()
        self.cleanup_total_size = 0
        self._last_cfg = None
        self.tb_preview = type('B', (), {'configure': lambda *a, **k: None})()
        self.tb_apply = type('B', (), {'configure': lambda *a, **k: None})()
        self.refresh_cleanup_calls = 0
        self.refresh_dashboard_calls = 0
        self.save_scan_cache_calls = 0

    def _update_cleanup_summary(self, cfg=None):
        pass

    def _update_cleanup_tree(self):
        pass

    def _sync_cleaner_state(self):
        pass

    def _sync_home_state(self, **kw):
        pass

    def _update_context_panel(self):
        pass

    def _maybe_finish_pending_shutdown(self):
        pass

    def refresh_dashboard(self):
        self.refresh_dashboard_calls += 1

    def _save_scan_cache(self):
        self.save_scan_cache_calls += 1

    def refresh_cleanup(self):
        self.refresh_cleanup_calls += 1


def test_cancel_with_candidates_keeps_cleanup_items():
    """The core scan-rescue fix: Stop Scan must not discard partial results."""
    import startup_manager_gui as gui

    app = _FinishWorkerStub()
    partial = [
        {'path': r'C:\Downloads\a.zip', 'reason': 'installer/archive', 'size': 10},
        {'path': r'C:\Downloads\b.tmp', 'reason': 'zero-byte', 'size': 0},
    ]
    result = {'items': partial, 'cancelled': True, 'cfg': {'paths': []}}
    gui.StartupManagerGUI._finish_scan_worker(app, result, None)

    assert app.cleanup_items == partial
    assert app.cleanup_selected == {0, 1}
    assert app.cleanup_total_size == 10
    assert app._scan_stopped is True
    assert app._scan_session_done is True
    assert app.refresh_cleanup_calls == 0, 'stop must not trigger another scan'


def test_cancel_with_no_candidates_is_honest_empty_state():
    import startup_manager_gui as gui

    app = _FinishWorkerStub()
    result = {'items': [], 'cancelled': True, 'cfg': {'paths': []}}
    gui.StartupManagerGUI._finish_scan_worker(app, result, None)

    assert app.cleanup_items == []
    assert app._scan_stopped is True
    assert app._scan_session_done is True
    assert app.refresh_cleanup_calls == 0


def test_cancel_does_not_auto_restart_scan():
    import startup_manager_gui as gui

    app = _FinishWorkerStub()
    result = {'items': [{'path': 'x', 'reason': 'zero-byte', 'size': 0}], 'cancelled': True, 'cfg': None}
    gui.StartupManagerGUI._finish_scan_worker(app, result, None)
    assert app.refresh_cleanup_calls == 0


def test_completed_scan_with_limit_reached_keeps_items_and_flags_limit():
    import startup_manager_gui as gui

    app = _FinishWorkerStub()
    partial = [{'path': 'x', 'reason': 'large-file', 'size': 500}]
    result = {
        'items': partial,
        'cancelled': False,
        'cfg': {'paths': []},
        'limit_reached': True,
        'limit_reason': 'max files (3000000) reached',
    }
    gui.StartupManagerGUI._finish_scan_worker(app, result, None)

    assert app.cleanup_items == partial
    assert app._scan_stopped is False
    assert app._scan_limit_reached is True


def test_tray_stop_scan_wires_to_app():
    from ui.tray import TrayController

    class App:
        def __init__(self):
            self.stopped = False

        def after(self, _ms, fn):
            fn()

        def stop_scan(self):
            self.stopped = True

    app = App()
    tray = TrayController(app)
    tray._on_stop_scan(None, None)
    assert app.stopped is True
