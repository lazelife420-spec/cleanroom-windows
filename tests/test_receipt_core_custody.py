"""Direct unit tests for receipt_core.custody — parity with proof.py shim."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import proof
from receipt_core import custody


def _entry(dest, size=10, src=None, reason='large-file'):
    return {'src': src or f'C:\\junk\\{Path(dest).name}', 'dest': str(dest),
            'reason': reason, 'size': size, 'when': '2026-06-10T12:00:00'}


def test_verify_entries_matches_proof_shim(tmp_path):
    present = tmp_path / 'a.bin'
    present.write_bytes(b'x' * 64)
    folder = tmp_path / 'leftover_dir'
    (folder / 'sub').mkdir(parents=True)
    (folder / 'sub' / 'f.txt').write_bytes(b'y' * 32)
    entries = [
        _entry(present, size=64),
        _entry(folder, size=32),
        _entry(tmp_path / 'gone.bin', size=99),
    ]
    core = custody.verify_entries(entries)
    shim = proof.verify_entries(entries)
    assert core == shim


def test_build_proof_matches_proof_shim(tmp_path):
    f = tmp_path / 'kept.bin'
    f.write_bytes(b'z' * 100)
    entries = [_entry(f, size=100)]
    core = custody.build_proof(1000, 1300, entries)
    shim = proof.build_proof(1000, 1300, entries)
    assert core == shim


def test_format_proof_matches_proof_shim(tmp_path):
    f = tmp_path / 'kept.bin'
    f.write_bytes(b'z' * 100)
    prf = custody.build_proof(10_000_000, 10_000_100, [_entry(f, size=1024 * 1024)])
    assert custody.format_proof(prf) == proof.format_proof(prf)


def test_format_proof_flags_missing_via_core(tmp_path):
    prf = custody.build_proof(0, 0, [_entry(tmp_path / 'gone.bin')])
    text = '\n'.join(custody.format_proof(prf))
    assert 'WARNING' in text
    assert '0/1' in text


def test_disk_free_and_volume_of_via_core(tmp_path):
    assert custody.disk_free(tmp_path) == proof.disk_free(tmp_path)
    assert custody.volume_of(tmp_path) == proof.volume_of(tmp_path)
    assert custody.disk_free(tmp_path) > 0


# --- action-aware custody: delete/trash/prune are not false gaps ------------

def test_archived_entry_with_existing_destination_passes(tmp_path):
    """1. An 'archived' entry whose destination exists is verified normally."""
    dest = tmp_path / 'kept.zip'
    dest.write_bytes(b'x' * 20)
    entries = [{'action': 'archived', 'src': r'C:\src\kept.zip', 'dest': str(dest), 'size': 20}]
    result = custody.verify_entries(entries)
    assert result == {'total': 1, 'verified': 1, 'missing': 0, 'missing_items': [], 'bytes_in_custody': 20}


def test_archived_entry_with_missing_destination_fails(tmp_path):
    """2. An 'archived' entry whose destination is gone is a genuine gap."""
    gone = tmp_path / 'gone.zip'
    entries = [{'action': 'archived', 'src': r'C:\src\gone.zip', 'dest': str(gone), 'size': 20}]
    result = custody.verify_entries(entries)
    assert result['total'] == 1
    assert result['missing'] == 1
    assert 'gone.zip' in result['missing_items'][0]


def test_permanent_delete_descriptive_dest_is_not_treated_as_a_path():
    """3. dest='permanently deleted' (main.py::apply_actions) must never be
    Path.exists()-checked -- it's a descriptive marker, not a location."""
    entries = [{'action': 'deleted', 'src': r'C:\junk\a.tmp',
                'dest': 'permanently deleted', 'size': 5}]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0
    assert result['missing_items'] == []


def test_trashed_descriptive_dest_is_not_treated_as_a_path():
    """send2trash path: dest='Recycle Bin', action='trashed'."""
    entries = [{'action': 'trashed', 'src': r'C:\junk\b.tmp',
                'dest': 'Recycle Bin', 'size': 5}]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0


def test_multiple_deletes_do_not_accumulate_false_gaps():
    """4. A history of many successful deletes must never grow 'missing'."""
    entries = [
        {'action': 'deleted', 'src': f'C:\\junk\\d{i}.tmp',
         'dest': 'permanently deleted', 'size': 1}
        for i in range(25)
    ] + [
        {'action': 'trashed', 'src': f'C:\\junk\\t{i}.tmp',
         'dest': 'Recycle Bin', 'size': 1}
        for i in range(25)
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0
    assert result['missing_items'] == []


def test_unrecognized_action_with_missing_destination_still_flags_a_gap(tmp_path):
    """5. Malformed/unrecognized evidence must NOT get a free pass -- only the
    specifically-handled delete/trash/prune markers are excluded (deny-list,
    not allow-list). An entry with an unknown action and a real, missing
    destination is still a detectable gap."""
    gone = tmp_path / 'gone.bin'
    entries = [{'action': 'delete_failed', 'src': r'C:\junk\weird.bin',
                'dest': str(gone), 'size': 5}]
    result = custody.verify_entries(entries)
    assert result['total'] == 1
    assert result['missing'] == 1


def test_legacy_entries_without_action_field_use_prior_path_behavior(tmp_path):
    """6. Entries predating the 'action' field (no key at all) keep their
    original path-existence semantics exactly -- present passes, missing
    fails. This is the exact shape written by callers that never set
    'action', and by the pre-fix log format."""
    present = tmp_path / 'present.bin'
    present.write_bytes(b'z' * 8)
    gone = tmp_path / 'gone.bin'
    entries = [
        {'src': 'x', 'dest': str(present), 'size': 8},
        {'src': 'y', 'dest': str(gone), 'size': 8},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 2
    assert result['verified'] == 1
    assert result['missing'] == 1


def test_successful_deletes_leave_custody_fully_valid_alongside_real_archive(tmp_path):
    """7. The scenario behind the LIMIT_REACHED_WITH_RESULTS red-tone symptom:
    a log mixing a valid archived item with successful deletes must report
    missing == 0, so startup_manager_gui._sync_home_state's
    `elif custody_missing:` branch has nothing to fire on and an unrelated
    hero state (e.g. "Scan limit reached") is not recolored as an error.
    This tests the actual cause; the live-app rendering itself is covered by
    the disposable runtime proof, not a Tk-dependent unit test here."""
    kept = tmp_path / 'kept.zip'
    kept.write_bytes(b'x' * 10)
    entries = [
        {'action': 'archived', 'src': r'C:\src\kept.zip', 'dest': str(kept), 'size': 10},
        {'action': 'deleted', 'src': r'C:\junk\a.tmp', 'dest': 'permanently deleted', 'size': 1},
        {'action': 'trashed', 'src': r'C:\junk\b.tmp', 'dest': 'Recycle Bin', 'size': 1},
    ]
    result = custody.verify_entries(entries)
    assert result['missing'] == 0
    assert result['verified'] == 1


def test_real_gap_still_flagged_alongside_unrelated_successful_deletes(tmp_path):
    """8. A genuine custody gap must still surface even when the same log
    contains successful, correctly-excluded delete entries -- the fix must
    not become a blanket suppressor."""
    gone = tmp_path / 'gone.zip'
    entries = [
        {'action': 'archived', 'src': r'C:\src\gone.zip', 'dest': str(gone), 'size': 10},
        {'action': 'deleted', 'src': r'C:\junk\a.tmp', 'dest': 'permanently deleted', 'size': 1},
    ]
    result = custody.verify_entries(entries)
    assert result['missing'] == 1
    assert result['total'] == 1
    prf = custody.build_proof(0, 0, entries)
    text = '\n'.join(custody.format_proof(prf))
    assert 'WARNING' in text


def test_prune_match_is_full_path_not_filename_only(tmp_path):
    """The prune cross-reference must key on the whole normalized destination,
    never just the basename -- two different files that happen to share a
    name must not let one's prune excuse the other's genuine gap."""
    dir_a = tmp_path / 'a'
    dir_b = tmp_path / 'b'
    dir_a.mkdir()
    dir_b.mkdir()
    pruned = dir_a / 'installer.exe'      # intentionally pruned, dest gone
    still_missing = dir_b / 'installer.exe'  # same basename, different dir, genuinely missing
    entries = [
        {'action': 'archived', 'src': r'C:\src\a.exe', 'dest': str(pruned), 'size': 10},
        {'action': 'prune', 'src': r'C:\src\a.exe', 'dest': str(pruned), 'size': 10},
        {'action': 'archived', 'src': r'C:\src\b.exe', 'dest': str(still_missing), 'size': 10},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 1
    assert result['missing'] == 1
    assert 'b' in result['missing_items'][0].lower() or str(dir_b) in result['missing_items'][0]


def test_prune_match_is_case_and_separator_normalized(tmp_path):
    """Windows paths are case-insensitive; an archive entry recorded with
    different casing than its later prune entry must still be recognized as
    the same destination, not read as two different files."""
    dest = tmp_path / 'Installer.EXE'
    dest_upper_dir = str(dest).upper()
    entries = [
        {'action': 'archived', 'src': r'C:\src\a.exe', 'dest': str(dest), 'size': 10},
        {'action': 'prune', 'src': r'C:\src\a.exe', 'dest': dest_upper_dir, 'size': 10},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0


def test_non_dict_entries_in_the_list_do_not_crash_verification(tmp_path):
    """8. A corrupt/malformed log row (not even a dict) must be skipped, not
    crash the whole custody pass."""
    present = tmp_path / 'ok.bin'
    present.write_bytes(b'x')
    entries = [
        None,
        'not-a-dict',
        42,
        {'action': 'archived', 'src': r'C:\src\ok.bin', 'dest': str(present), 'size': 1},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 1
    assert result['verified'] == 1


def test_non_string_dest_does_not_crash_verification():
    """8. A malformed dest (wrong type) must not raise -- Path() can't accept
    arbitrary objects, so this exercises the defensive fallback."""
    entries = [{'action': 'archived', 'src': 'x', 'dest': 12345, 'size': 1}]
    result = custody.verify_entries(entries)
    assert result['total'] == 1
    assert result['missing'] == 1


def test_action_value_normalized_before_comparison():
    """1. Action comparison is case/whitespace-insensitive, matching how the
    actual writers could vary without silently losing the exemption."""
    entries = [
        {'action': ' Deleted ', 'src': r'C:\junk\a.tmp', 'dest': 'permanently deleted', 'size': 1},
        {'action': 'TRASHED', 'src': r'C:\junk\b.tmp', 'dest': 'Recycle Bin', 'size': 1},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0


def test_pruned_archive_entry_does_not_double_report_as_missing(tmp_path):
    """Bonus: archive_custody.py::apply_prune writes an 'action': 'prune' log
    row with the SAME dest as the original 'archived' entry, and physically
    removes that destination on purpose. Neither the prune entry nor the now-
    stale original 'archived' entry for that same destination should read as
    a gap."""
    pruned_dest = tmp_path / 'pruned.zip'  # intentionally does not exist on disk
    entries = [
        {'action': 'archived', 'src': r'C:\src\pruned.zip', 'dest': str(pruned_dest), 'size': 10},
        {'action': 'prune', 'src': r'C:\src\pruned.zip', 'dest': str(pruned_dest),
         'size': 10, 'reason': 'prune-archive'},
    ]
    result = custody.verify_entries(entries)
    assert result['total'] == 0
    assert result['missing'] == 0
