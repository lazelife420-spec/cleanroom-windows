#!/usr/bin/env python3
"""Shell-invoked archive actions (Explorer context menus, CLI flags)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import cleanup_log_io
import file_transactions


def _load_config(config_path=None):
    try:
        import main as cleanup_main
    except ImportError:
        return {}
    path = Path(config_path) if config_path else cleanup_main.default_config_path()
    try:
        return cleanup_main.load_config(path) or {}
    except Exception:
        return {}


def _log_path(cfg):
    log_file = cfg.get('log_file')
    if log_file:
        return Path(log_file)
    try:
        import brand
        return brand.user_data_dir() / 'cleanup_log.json'
    except Exception:
        return Path('cleanup_log.json')


def _dir_size(path):
    try:
        return sum(f.stat().st_size for f in Path(path).rglob('*') if f.is_file())
    except OSError:
        return 0


def _archive_dir(cfg):
    return Path(cfg.get('archive_dir') or Path.home() / 'Downloads' / 'cleanup_archive')


def _is_under_archive(path, archive_dir):
    try:
        Path(path).resolve().relative_to(Path(archive_dir).resolve())
        return True
    except (ValueError, OSError):
        return False


def archive_path(path, config_path=None, reason='shell-archive'):
    """Move a file or folder into the configured archive folder and log it."""
    src = Path(path)
    if not src.exists():
        return False, f'Path not found: {src}'
    cfg = _load_config(config_path)
    archive_dir = _archive_dir(cfg)
    if _is_under_archive(src, archive_dir):
        return False, 'This path is already inside the archive.'
    try:
        is_dir = src.is_dir()
        entry = {'src': str(src), 'reason': reason, 'action': 'archived',
                 'size': _dir_size(src) if is_dir else src.stat().st_size,
                 'when': datetime.now().isoformat(timespec='seconds')}
        if is_dir:
            entry['kind'] = 'directory'
        with cleanup_log_io.ActionJournal(_log_path(cfg)) as journal:
            def before_move(dest):
                entry['dest'] = str(dest)
                journal.stage(entry)
            move = file_transactions.move_directory if is_dir else file_transactions.move_file
            dest = move(src, archive_dir, before_move=before_move)
            journal.commit([entry])
    except (OSError, ValueError) as e:
        return False, str(e)
    return True, f'Archived to {dest}'


def delete_archive_path(path, config_path=None):
    """Delete an archived copy when path matches custody dest (file or folder)."""
    target = str(Path(path))
    p = Path(target)
    if not p.exists():
        return False, f'Archive path not found: {target}'
    cfg = _load_config(config_path)
    archive_dir = _archive_dir(cfg)
    if not _is_under_archive(p, archive_dir):
        return False, 'Refusing delete: path is not under the Final Zero archive folder.'
    log_path = _log_path(cfg)
    try:
        import archive_custody as ac
        import restore as restore_module
    except ImportError:
        return False, 'Archive modules unavailable'
    actions = []
    if log_path.is_file():
        try:
            actions = restore_module.load_log(str(log_path))
        except Exception:
            actions = []
    records = ac.build_archive_records(actions, config=cfg)
    matches = [r for r in records if str(r.get('dest') or '') == target]
    if not matches:
        return False, 'No Final Zero custody record for this path.'
    result = ac.apply_prune(matches, log_path, dry_run=False)
    n = len(result.get('pruned') or [])
    if n == 0:
        skipped = result.get('skipped') or []
        reason = skipped[0].get('reason', 'unknown') if skipped else 'unknown'
        return False, f'Could not delete: {reason}'
    return True, f'Deleted {n} archived item(s) from custody.'


def shell_archive_cli(argv_paths, config_path=None):
    if not argv_paths:
        return 2
    code = 0
    for p in argv_paths:
        ok, msg = archive_path(p, config_path=config_path)
        print(msg)
        if not ok:
            code = 1
    return code


def shell_delete_archive_cli(argv_paths, config_path=None):
    if not argv_paths:
        return 2
    code = 0
    for p in argv_paths:
        ok, msg = delete_archive_path(p, config_path=config_path)
        print(msg)
        if not ok:
            code = 1
    return code
