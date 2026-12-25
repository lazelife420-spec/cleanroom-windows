"""Tests for foundry_monitor.profile — safe, atomic migration and profile paths.

Verification covers 6 required migration scenarios:
1. Clean install (no legacy folder exists)
2. Standard upgrade migration (legacy folder with preferences, actions, session events)
3. Idempotency (repeated calls perform 0 additional work and return immediately)
4. Non-destructive merge (existing modern files are never overwritten)
5. Symlink / Junction rejection (refuses to traverse or follow links/junctions)
6. Corrupted / Interrupted recovery (staging .tmp files cleaned up, retryable)

Also verifies helper path resolution and backward compatibility with refactored callers.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

import pytest
from PySide6.QtCore import QObject, Signal

from foundry_monitor import profile
from foundry_monitor import preferences


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


class Sink(QObject):
    observed = Signal(int, object)
    registered = False
    error = ''

    def start(self):
        self.registered = True
        return True

    def stop(self):
        self.registered = False


def dispose(*widgets):
    """Polymorphically teardown Qt widgets, worker threads, and windows cleanly."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    qapp = QApplication.instance()
    for widget in widgets:
        if widget is None:
            continue
        if hasattr(widget, 'request_quit'):
            widget.request_quit()
            deadline = time.monotonic() + 3
            while not getattr(widget, '_shutdown_complete', False) and time.monotonic() < deadline:
                if qapp:
                    qapp.processEvents()
                time.sleep(0.005)
            assert getattr(widget, '_shutdown_complete', True), f'{widget} failed to shut down cleanly'
        if hasattr(widget, 'shutdown'):
            widget.shutdown()
        if hasattr(widget, 'writer') and hasattr(widget.writer, 'stop'):
            widget.writer.stop()
            if hasattr(widget.writer, 'finished'):
                widget.writer.finished.wait(1)
        if hasattr(widget, 'worker') and hasattr(widget.worker, 'thread') and widget.worker.thread:
            widget.worker.thread.join(1)
        if hasattr(widget, 'close') and not getattr(widget, '_shutdown_complete', False):
            widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if qapp:
        qapp.processEvents()


@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def reset_migration_state(monkeypatch):
    """Ensure every test begins with a fresh migration cache state."""
    monkeypatch.setattr(profile, '_migrated', False, raising=False)


# ==============================================================================
# Scenario 1: Clean Install
# ==============================================================================

def test_clean_install_initializes_profile_without_receipt(tmp_path, monkeypatch):
    """When no legacy directory exists, modern profile is created without receipt."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is False
    assert receipt is None

    modern = profile.profile_dir()
    assert modern == tmp_path / 'ShadowState'
    assert modern.is_dir()
    assert not (modern / 'migration_receipt.txt').exists()

    # Default preferences can be loaded cleanly
    prefs, err = preferences.load_preferences()
    assert err == ''
    assert prefs['schema'] == 1
    assert prefs['tray_enabled'] is True


# ==============================================================================
# Scenario 2: Standard Upgrade Migration
# ==============================================================================

def test_standard_upgrade_migration(tmp_path, monkeypatch):
    """Migrates FoundryMonitor to ShadowState with SHA-256 match, mtime, and receipt."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    # Setup legacy files
    prefs_data = {'schema': 1, 'tray_enabled': True, 'history_seconds': 300, 'interval_ms': 2000}
    (legacy / 'preferences.json').write_text(json.dumps(prefs_data), encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"event": "test_action", "pid": 100}\n', encoding='utf-8')
    (legacy / 'session-events.jsonl').write_text('{"event": "Locked", "session": 1}\n', encoding='utf-8')

    sub = legacy / 'dumps'
    sub.mkdir()
    (sub / 'sample.dmp').write_bytes(b'DUMP_HEADER_FIXTURE_BYTES_12345678')

    # Record baseline hashes and timestamps
    original_hashes = {p.relative_to(legacy): _sha256(p) for p in legacy.rglob('*') if p.is_file()}
    original_mtimes = {p.relative_to(legacy): p.stat().st_mtime for p in legacy.rglob('*') if p.is_file()}
    assert len(original_hashes) == 4

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt is not None
    assert receipt.exists()
    assert receipt == tmp_path / 'ShadowState' / 'migration_receipt.txt'

    # Verify receipt contents
    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'MIGRATION RECEIPT' in receipt_text
    assert 'FoundryMonitor' in receipt_text
    assert 'ShadowState' in receipt_text
    assert 'The Proof Foundry' in receipt_text
    assert 'Files copied:  4' in receipt_text
    assert 'preferences.json' in receipt_text
    assert 'actions.jsonl' in receipt_text

    modern = tmp_path / 'ShadowState'
    # Verify byte-identical copies & mtime preservation
    for rel, digest in original_hashes.items():
        migrated_file = modern / rel
        assert migrated_file.exists(), f"Migrated file missing: {rel}"
        assert _sha256(migrated_file) == digest, f"Digest mismatch on {rel}"
        assert abs(migrated_file.stat().st_mtime - original_mtimes[rel]) < 0.02, f"mtime mismatch on {rel}"

    # Verify legacy directory is completely untouched as an immutable backup
    for rel, digest in original_hashes.items():
        src_file = legacy / rel
        assert src_file.exists(), f"Legacy file removed: {rel}"
        assert _sha256(src_file) == digest
        assert abs(src_file.stat().st_mtime - original_mtimes[rel]) < 0.02

    # Verify preferences load from migrated file
    loaded_prefs, err = preferences.load_preferences()
    assert err == ''
    assert loaded_prefs['history_seconds'] == 300
    assert loaded_prefs['interval_ms'] == 2000


# ==============================================================================
# Scenario 3: Idempotency & Fast Path
# ==============================================================================

def test_migration_idempotency_and_fast_path(tmp_path, monkeypatch):
    """Repeated calls to ensure_migrated perform 0 additional work and return fast."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'preferences.json').write_text('{"schema": 1}', encoding='utf-8')

    migrated1, receipt1 = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated1 is True
    assert receipt1.exists()
    receipt_mtime = receipt1.stat().st_mtime
    receipt_digest = _sha256(receipt1)

    # Reset internal module memory cache to force disk check
    monkeypatch.setattr(profile, '_migrated', False, raising=False)

    t0 = time.perf_counter()
    migrated2, receipt2 = profile.ensure_migrated(base_dir=tmp_path)
    elapsed = time.perf_counter() - t0

    assert migrated2 is False
    assert receipt2 == receipt1
    assert elapsed < 0.05, f"Expected fast return, took {elapsed}s"
    assert receipt1.stat().st_mtime == receipt_mtime
    assert _sha256(receipt1) == receipt_digest

    # Adding a file to legacy after receipt creation is ignored
    (legacy / 'stray.txt').write_text('stray', encoding='utf-8')
    monkeypatch.setattr(profile, '_migrated', False, raising=False)
    migrated3, _ = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated3 is False
    assert not (tmp_path / 'ShadowState' / 'stray.txt').exists()


# ==============================================================================
# Scenario 4: Non-Destructive Merge
# ==============================================================================

def test_non_destructive_merge_preserves_existing_modern_files(tmp_path, monkeypatch):
    """Pre-existing modern files are never overwritten during migration."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    modern = tmp_path / 'ShadowState'
    modern.mkdir(parents=True)

    # Modern preferences already customized
    modern_prefs = {'schema': 1, 'history_seconds': 600, 'tray_enabled': False}
    (modern / 'preferences.json').write_text(json.dumps(modern_prefs), encoding='utf-8')
    modern_mtime = (modern / 'preferences.json').stat().st_mtime
    modern_digest = _sha256(modern / 'preferences.json')

    # Legacy directory has older preferences and an action journal
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    legacy_prefs = {'schema': 1, 'history_seconds': 60, 'tray_enabled': True}
    (legacy / 'preferences.json').write_text(json.dumps(legacy_prefs), encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"event": "old_action"}\n', encoding='utf-8')

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    # Modern preferences were NOT overwritten
    assert _sha256(modern / 'preferences.json') == modern_digest
    assert (modern / 'preferences.json').stat().st_mtime == modern_mtime
    loaded, _ = preferences.load_preferences()
    assert loaded['history_seconds'] == 600

    # Missing action journal was merged
    assert (modern / 'actions.jsonl').exists()
    assert (modern / 'actions.jsonl').read_text(encoding='utf-8') == '{"event": "old_action"}\n'

    # Receipt records only 1 copied file
    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'Files copied:  1' in receipt_text


# ==============================================================================
# Scenario 5: Symlink / Junction Rejection
# ==============================================================================

def test_symlink_rejection_on_legacy_directory(tmp_path):
    """Refuses to migrate if legacy directory is a symlink."""
    target = tmp_path / 'outside_data'
    target.mkdir()
    (target / 'secret.txt').write_text('confidential', encoding='utf-8')

    legacy = tmp_path / 'FoundryMonitor'
    try:
        legacy.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")

    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (tmp_path / 'ShadowState' / 'secret.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


@pytest.mark.skipif(os.name != 'nt', reason="NTFS junctions are Windows-specific")
def test_junction_rejection_on_legacy_directory(tmp_path):
    """Refuses to migrate if legacy directory is an NTFS junction."""
    import _winapi
    target = tmp_path / 'outside_target'
    target.mkdir()
    (target / 'data.txt').write_text('data', encoding='utf-8')

    legacy = tmp_path / 'FoundryMonitor'
    _winapi.CreateJunction(str(target), str(legacy))

    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (tmp_path / 'ShadowState' / 'data.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


def test_symlink_rejection_on_nested_legacy_file(tmp_path):
    """Refuses to migrate if an item inside legacy directory is a symlink."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'normal.txt').write_text('normal', encoding='utf-8')

    outside_file = tmp_path / 'secret.txt'
    outside_file.write_text('secret', encoding='utf-8')

    try:
        (legacy / 'linked_file.txt').symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")

    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (tmp_path / 'ShadowState' / 'linked_file.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


@pytest.mark.skipif(os.name != 'nt', reason="NTFS junctions are Windows-specific")
def test_junction_rejection_on_nested_legacy_directory(tmp_path):
    """Refuses to migrate if a nested folder inside legacy is an NTFS junction."""
    import _winapi
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'normal.txt').write_text('normal', encoding='utf-8')

    outside_dir = tmp_path / 'outside_dir'
    outside_dir.mkdir()
    (outside_dir / 'external.txt').write_text('external', encoding='utf-8')

    nested_junc = legacy / 'linked_folder'
    _winapi.CreateJunction(str(outside_dir), str(nested_junc))

    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (tmp_path / 'ShadowState' / 'linked_folder').exists()
    assert not (tmp_path / 'ShadowState' / 'external.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


@pytest.mark.skipif(os.name != 'nt', reason="NTFS junctions are Windows-specific")
def test_destination_junction_rejection(tmp_path):
    """Refuses to migrate if destination directory (ShadowState) is an NTFS junction."""
    import _winapi
    target = tmp_path / 'outside_target'
    target.mkdir()

    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'preferences.json').write_text('{"schema": 1}', encoding='utf-8')

    dest = tmp_path / 'ShadowState'
    _winapi.CreateJunction(str(target), str(dest))

    with pytest.raises(ValueError, match=r'Refusing to migrate to linked destination directory'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (target / 'preferences.json').exists()


def test_destination_symlink_rejection(tmp_path):
    """Refuses to migrate if destination directory is a symlink."""
    target = tmp_path / 'outside_target'
    target.mkdir()

    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'preferences.json').write_text('{"schema": 1}', encoding='utf-8')

    dest = tmp_path / 'ShadowState'
    try:
        dest.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")

    with pytest.raises(ValueError, match=r'Refusing to migrate to linked destination directory'):
        profile.ensure_migrated(base_dir=tmp_path)

    assert not (target / 'preferences.json').exists()


# ==============================================================================
# Scenario 6: Corrupted / Interrupted Recovery & Atomicity
# ==============================================================================

def test_file_mutation_mid_copy_aborts_and_cleans_temporary_files(tmp_path, monkeypatch):
    """If source data mutates during copy, hash mismatch raises and cleans up temp files."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    source_file = legacy / 'data.bin'
    source_file.write_bytes(b'INITIAL_BYTES_VERSION_1')

    real_copyfile = shutil.copyfile
    def mutating_copy(src, dst, **kwargs):
        res = real_copyfile(src, dst, **kwargs)
        # Mutate the source file immediately after copy so post-hash check fails
        source_file.write_bytes(b'MUTATED_BYTES_VERSION_2')
        return res

    monkeypatch.setattr(shutil, 'copyfile', mutating_copy)

    with pytest.raises(OSError, match=r'(?i)changed during migration|retry'):
        profile.ensure_migrated(base_dir=tmp_path)

    modern = tmp_path / 'ShadowState'
    # No temporary staging files left behind
    assert list(modern.glob('*.tmp')) == []
    assert not (modern / 'data.bin').exists()
    assert not (modern / 'migration_receipt.txt').exists()

    # Retry verification after mutation stops
    monkeypatch.undo()
    source_file.write_bytes(b'STABILIZED_BYTES')

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()
    assert (modern / 'data.bin').read_bytes() == b'STABILIZED_BYTES'


def test_interrupted_copy_leaves_destination_clean_and_retryable(tmp_path, monkeypatch):
    """If I/O fails mid-migration, staging files are removed and process is retryable."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'file1.txt').write_text('file1', encoding='utf-8')
    (legacy / 'file2.txt').write_text('file2', encoding='utf-8')

    call_count = [0]
    real_copyfile = shutil.copyfile
    def failing_copy(src, dst, **kwargs):
        call_count[0] += 1
        if call_count[0] == 2:
            raise OSError("Simulated disk full")
        return real_copyfile(src, dst, **kwargs)

    monkeypatch.setattr(shutil, 'copyfile', failing_copy)

    with pytest.raises(OSError, match="Simulated disk full"):
        profile.ensure_migrated(base_dir=tmp_path)

    modern = tmp_path / 'ShadowState'
    assert list(modern.glob('*.tmp')) == []
    assert not (modern / 'migration_receipt.txt').exists()

    # Fix simulated disk failure and retry
    monkeypatch.undo()
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()
    assert (modern / 'file1.txt').read_text(encoding='utf-8') == 'file1'
    assert (modern / 'file2.txt').read_text(encoding='utf-8') == 'file2'


# ==============================================================================
# Helper Unit Tests & Environment Isolation
# ==============================================================================

def test_profile_dir_resolves_localappdata(tmp_path, monkeypatch):
    """profile_dir respects LOCALAPPDATA environment variable."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    p = profile.profile_dir()
    assert p == tmp_path / 'ShadowState'
    assert p.is_dir()


def test_profile_dir_fallback_without_localappdata(tmp_path, monkeypatch):
    """profile_dir falls back to Path.home() / AppData / Local when LOCALAPPDATA unset."""
    fake_home = tmp_path / 'fake_home'
    fake_home.mkdir()
    monkeypatch.setattr(Path, 'home', lambda: fake_home)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    p = profile.profile_dir()
    assert p == fake_home / 'AppData' / 'Local' / 'ShadowState'
    assert p.is_dir()


def test_subsystem_journal_paths(tmp_path, monkeypatch):
    """Subsystem paths point to designated files within profile_dir."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    assert profile.preference_path() == tmp_path / 'ShadowState' / 'preferences.json'
    assert profile.action_journal_path() == tmp_path / 'ShadowState' / 'actions.jsonl'
    assert profile.session_journal_path() == tmp_path / 'ShadowState' / 'session-events.jsonl'


def test_refactored_callers_default_to_profile(app, tmp_path, monkeypatch):
    """Callers use profile helpers by default but respect custom overrides."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))

    # preferences.py default
    assert preferences.preference_path() == profile.preference_path()
    assert preferences.preference_path() == tmp_path / 'ShadowState' / 'preferences.json'

    # service_control.py default
    from foundry_monitor import service_control
    assert service_control.default_journal() == profile.action_journal_path()
    assert service_control.default_journal() == tmp_path / 'ShadowState' / 'actions.jsonl'

    # session_journal.py default vs custom override
    from foundry_monitor.session_journal import SessionJournalPage
    custom_path = tmp_path / 'custom_journal.jsonl'
    page_custom = SessionJournalPage(path=custom_path, sink_factory=Sink)
    page_default = SessionJournalPage(sink_factory=Sink)

    # process_panel.py default vs custom override
    from foundry_monitor.process_panel import ProcessInspector
    from foundry_monitor.backend import ProcessIdentity
    identity = ProcessIdentity(pid=os.getpid(), created=time.time(), executable=sys.executable)
    inspector_default = ProcessInspector(None, identity, auto_start=False)
    inspector_custom = ProcessInspector(None, identity, auto_start=False, journal=custom_path)

    # window.py default vs custom override
    from foundry_monitor.window import MonitorWindow
    win_default = MonitorWindow(enable_tray=False)
    custom_profile = tmp_path / 'custom_profile'
    win_custom = MonitorWindow(enable_tray=False, profile_dir=custom_profile)

    try:
        assert page_custom.path == custom_path
        assert page_default.path == profile.session_journal_path()
        assert inspector_default.journal == profile.action_journal_path()
        assert inspector_custom.journal == custom_path
        assert win_default.profile == profile.profile_dir()
        assert win_default.profile == tmp_path / 'ShadowState'
        assert win_custom.profile == custom_profile
    finally:
        dispose(page_custom, page_default, inspector_default, inspector_custom, win_default, win_custom)
