"""A reviewed leftover batch must still describe the same folders at apply time."""
import pytest

import uninstaller
from tests.test_qt_desktop import native as native_fixture, qt_app  # noqa: F401

native = native_fixture


@pytest.mark.parametrize('operation', ['archive_leftovers', 'delete_leftovers'])
def test_changed_leftover_refuses_entire_reviewed_batch(native, monkeypatch, operation):
    w, _, folder = native
    paths = [folder / name for name in ('ExampleCache', 'ExampleSettings')]
    for target in paths:
        target.mkdir()
        (target / 'data.txt').write_text('old')
    monkeypatch.setattr(uninstaller, 'find_leftovers', lambda *args, **kwargs: [str(p) for p in paths])
    rows = w.service.find_leftovers({'name': 'Example'})['rows']
    assert len(rows) == 2 and all(r['_folder_fingerprint'] for r in rows)
    (paths[1] / 'data.txt').write_text('new')
    with pytest.raises(ValueError, match='changed after review'):
        getattr(w.service, operation)(rows)
    assert all(p.is_dir() for p in paths)
    assert not w.service.log_path.exists()


def test_unchanged_leftover_review_archives_and_restores_exact_payload(native, monkeypatch):
    w, _, folder = native
    target = folder / 'ExampleCache'
    target.mkdir()
    (target / 'data.txt').write_text('reviewed payload')
    monkeypatch.setattr(uninstaller, 'find_leftovers', lambda *args, **kwargs: [str(target)])
    rows = w.service.find_leftovers({'name': 'Example'})['rows']
    result = w.service.archive_leftovers(rows)
    assert len(result['moved']) == 1 and not result['failed']
    assert not target.exists()
    restored = w.service.restore(result['snapshot']['records'])
    assert restored['results'][0]['ok']
    assert (target / 'data.txt').read_text() == 'reviewed payload'
