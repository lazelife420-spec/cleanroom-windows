import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import archive_runtime


def test_browse_archive_uses_supplied_log_file(tmp_path):
    archive_dir = tmp_path / 'archive'
    archive_dir.mkdir()
    archived = archive_dir / 'keep.txt'
    archived.write_text('payload', encoding='utf-8')

    supplied_log = tmp_path / 'custom_log.json'
    supplied_log.write_text(json.dumps([{
        'src': str(tmp_path / 'original.txt'),
        'dest': str(archived),
        'reason': 'large-file',
        'size': archived.stat().st_size,
        'when': '2026-07-06T10:00:00',
    }]), encoding='utf-8')

    cwd_log = tmp_path / 'cleanup_log.json'
    cwd_log.write_text('[]', encoding='utf-8')

    files = archive_runtime.browse_archive(str(archive_dir), limit=10, log_file=str(supplied_log))

    assert len(files) == 1
    assert files[0]['dest'] == str(archived)
    assert files[0]['reason'] == 'large-file'
