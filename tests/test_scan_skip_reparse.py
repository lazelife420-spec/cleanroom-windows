from pathlib import Path

import pytest

import main as cleanup_main


def test_scan_skips_broken_reparse_point(tmp_path, monkeypatch):
    normal = tmp_path / 'normal.txt'
    broken = tmp_path / 'broken_link_marker'
    normal.write_text('hello')
    broken.write_text('broken')

    orig_is_file = Path.is_file

    def fake_is_file(self):
        if str(self).endswith('broken_link_marker'):
            raise OSError(4392, 'The reparse point attribute is invalid')
        return orig_is_file(self)

    monkeypatch.setattr(Path, 'is_file', fake_is_file)

    cfg = {
        'paths': [str(tmp_path)],
        'age_days': {},
        'extensions_archive': [],
        'exclude_patterns': [],
        'whitelist': [],
    }

    candidates = list(cleanup_main.scan_candidates(cfg))
    assert isinstance(candidates, list)


def test_scan_reports_skipped_reparse_path(tmp_path, monkeypatch):
    broken = tmp_path / 'broken_link_marker'
    broken.write_text('broken')

    orig_is_file = Path.is_file

    def fake_is_file(self):
        if str(self).endswith('broken_link_marker'):
            raise OSError(4392, 'The reparse point attribute is invalid')
        return orig_is_file(self)

    monkeypatch.setattr(Path, 'is_file', fake_is_file)

    cfg = {
        'paths': [str(tmp_path)],
        'age_days': {},
        'extensions_archive': [],
        'exclude_patterns': [],
        'whitelist': [],
    }

    snapshots = []

    def on_progress(progress):
        snapshots.append(dict(progress))

    list(cleanup_main.scan_candidates(cfg, on_progress=on_progress))
    assert any(snapshot.get('skipped_paths') for snapshot in snapshots)
