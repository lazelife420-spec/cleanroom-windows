"""Scan lifecycle â€” cancel token, progress, and UI guards."""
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


