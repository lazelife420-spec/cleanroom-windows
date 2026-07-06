import json
import subprocess
import sys
from pathlib import Path


def test_restore_moves_file(tmp_path):
    ROOT = Path(__file__).resolve().parents[1]
    RESTORE = ROOT / 'restore.py'

    # create archive dir and original path under tmp
    original = tmp_path / 'original_dir' / 'file.txt'
    archive = tmp_path / 'archive_dir' / 'file.txt'
    archive.parent.mkdir(parents=True)
    original.parent.mkdir(parents=True)
    # create the archived file (dest) and ensure original does not exist
    archive.write_text('archived')
    if original.exists():
        original.unlink()

    plan = {'plan_time': 'test', 'archive_dir': str(archive.parent), 'actions': [{'src': str(original), 'dest': str(archive), 'reason': 'test', 'size': 7}]}
    plan_file = tmp_path / 'plan.json'
    plan_file.write_text(json.dumps(plan))

    # run restore in apply mode
    subprocess.run([sys.executable, str(RESTORE), '--log', str(plan_file), '--apply'], capture_output=True, text=True)
    # after apply, the archived file should have been moved to original
    assert original.exists()
    assert not archive.exists()
    # cleanup
    original.unlink()


def test_restore_apply_writeback_does_not_add_bom(tmp_path):
    """restore.py --apply must not prepend a UTF-8 BOM to the log file.

    A BOM here breaks main.py's plain-utf-8 log reader on the next cleanup
    run, which silently treats the whole log as empty and discards history.
    """
    ROOT = Path(__file__).resolve().parents[1]
    RESTORE = ROOT / 'restore.py'

    original = tmp_path / 'original_dir' / 'file.txt'
    archive = tmp_path / 'archive_dir' / 'file.txt'
    archive.parent.mkdir(parents=True)
    original.parent.mkdir(parents=True)
    archive.write_text('archived')

    log_entries = [{'src': str(original), 'dest': str(archive), 'reason': 'test', 'size': 7}]
    log_file = tmp_path / 'cleanup_log.json'
    log_file.write_text(json.dumps(log_entries), encoding='utf-8')

    subprocess.run([sys.executable, str(RESTORE), '--log', str(log_file), '--apply'],
                   capture_output=True, text=True)

    raw = log_file.read_bytes()
    assert not raw.startswith(b'\xef\xbb\xbf'), 'restore.py --apply must not write a UTF-8 BOM'

    # main.py's apply_actions reads the log with plain utf-8 (no BOM tolerance) --
    # confirm that read pattern still succeeds and sees both the original
    # archive entry and the appended restore record.
    parsed = json.loads(log_file.read_text(encoding='utf-8'))
    assert len(parsed) == 2
    assert parsed[0]['dest'] == str(archive)
    assert parsed[1]['action'] == 'restore'
