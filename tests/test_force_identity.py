"""Force removal must mutate the reviewed directories, not replacement data."""
import os
from pathlib import Path

import pytest

import cleanup_log_io
from tests.test_native_tools import setup_force, system_tools as tools_fixture

system_tools = tools_fixture


@pytest.mark.parametrize('action', ['archive', 'delete'])
def test_replaced_folder_at_same_path_rejects_whole_force_plan(system_tools, monkeypatch, tmp_path, action):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    preserved = tmp_path / 'preserved-reviewed-folder'
    folder.rename(preserved)
    folder.mkdir()
    replacement = folder / 'new-personal-data.txt'
    replacement.write_text('This is unrelated replacement data.', encoding='utf-8')

    with pytest.raises(ValueError, match='changed after review'):
        window.service.force_apply(plan['token'], [str(folder)], True, folder_action=action)

    assert replacement.read_text(encoding='utf-8') == 'This is unrelated replacement data.'
    assert (preserved / 'data.txt').read_text(encoding='utf-8') == 'preserved program data'
    assert 'ExampleApp' in registry.rows and not registry.deletes
    assert not cleanup_log_io.read_entries(window.service.log_path)


@pytest.mark.parametrize('action', ['archive', 'delete'])
def test_changed_existing_child_is_rejected_even_when_folder_root_is_unchanged(system_tools, monkeypatch, tmp_path, action):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    root_mtime = folder.stat().st_mtime_ns
    child = folder / 'data.txt'
    before = child.stat()
    child.write_text('X' * before.st_size, encoding='utf-8')
    os.utime(child, ns=(before.st_atime_ns, before.st_mtime_ns + 10_000_000))
    assert folder.stat().st_mtime_ns == root_mtime

    with pytest.raises(ValueError, match='changed after review'):
        window.service.force_apply(plan['token'], [str(folder)], True, folder_action=action)

    assert child.read_text(encoding='utf-8') == 'X' * before.st_size
    assert 'ExampleApp' in registry.rows and not registry.deletes
    assert not cleanup_log_io.read_entries(window.service.log_path)


@pytest.mark.parametrize('action', ['archive', 'delete'])
def test_stale_second_folder_prevents_mutating_first_folder_or_registration(system_tools, monkeypatch, tmp_path, action):
    window, _, registry, _ = system_tools
    program, changed = setup_force(window, registry, monkeypatch, tmp_path)
    first = tmp_path / 'FirstReviewedFolder'
    first.mkdir()
    (first / 'keep.txt').write_text('must survive the rejected batch', encoding='utf-8')
    monkeypatch.setattr(window.service, 'force_targets', lambda current: ([str(first), str(changed)], []))
    plan = window.service.force_preview(program)
    (changed / 'new-file.txt').write_text('added after review', encoding='utf-8')

    with pytest.raises(ValueError, match='changed after review'):
        window.service.force_apply(plan['token'], [str(first), str(changed)], True, folder_action=action)

    assert (first / 'keep.txt').is_file() and (changed / 'new-file.txt').is_file()
    assert 'ExampleApp' in registry.rows and not registry.deletes
    assert not window.service.archive_dir.exists()


@pytest.mark.parametrize('action', ['archive', 'delete'])
def test_folder_replaced_with_file_is_rejected_without_registry_changes(system_tools, monkeypatch, tmp_path, action):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    folder.rename(tmp_path / 'original-folder')
    folder.write_text('a replacement file', encoding='utf-8')

    with pytest.raises(ValueError, match='changed after review'):
        window.service.force_apply(plan['token'], [str(folder)], True, folder_action=action)

    assert folder.read_text(encoding='utf-8') == 'a replacement file'
    assert not registry.deletes


def test_unchanged_preview_still_allows_reviewed_archive_and_registry_remove(system_tools, monkeypatch, tmp_path):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    row = next(row for row in plan['rows'] if row['kind'] == 'Folder')
    assert row['size'] == (folder / 'data.txt').stat().st_size
    result = window.service.force_apply(plan['token'], [str(folder)], True)
    assert not result['failed']
    assert not folder.exists() and 'ExampleApp' not in registry.rows
    archived = Path(result['folders'][0]['dest'])
    assert (archived / 'data.txt').read_text(encoding='utf-8') == 'preserved program data'


def test_unchecked_changed_folder_is_not_a_removal_target(system_tools, monkeypatch, tmp_path):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    (folder / 'new-file.txt').write_text('not selected for removal', encoding='utf-8')
    result = window.service.force_apply(plan['token'], [], True, folder_action='delete')
    assert not result['failed'] and not result['folders']
    assert (folder / 'new-file.txt').is_file()
    assert 'ExampleApp' not in registry.rows


def test_folder_that_becomes_a_junction_is_rejected_before_any_mutation(system_tools, monkeypatch, tmp_path):
    window, _, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    plan = window.service.force_preview(program)
    original = getattr(Path, 'is_junction', lambda self: False)
    monkeypatch.setattr(Path, 'is_junction', lambda self: self == folder or original(self), raising=False)

    with pytest.raises(ValueError, match='protected'):
        window.service.force_apply(plan['token'], [str(folder)], True, folder_action='delete')

    assert (folder / 'data.txt').is_file()
    assert not registry.deletes
