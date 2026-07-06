#!/usr/bin/env python3
"""Shell-invoked archive actions (Explorer context menus, CLI flags)."""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import cleanup_log_io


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
    archive_dir.mkdir(parents=True, exist_ok=True)
    dest = archive_dir / src.name
    if dest.exists():
        dest = archive_dir / f'{datetime.now().strftime("%Y%m%d%H%M%S_")}{src.name}'
    try:
        if src.is_dir():
            size = _dir_size(src)
        else:
            size = src.stat().st_size
        shutil.move(str(src), str(dest))
    except OSError as e:
        return False, str(e)
    entry = {
        'src': str(src),
        'dest': str(dest),
        'reason': reason,
        'size': size,
        'when': datetime.now().isoformat(timespec='seconds'),
    }
    cleanup_log_io.append_entries(_log_path(cfg), [entry])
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
        return False, 'Refusing delete: path is not under the Cleanroom archive folder.'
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
        return False, 'No Cleanroom custody record for this path.'
    result = ac.apply_prune(matches, log_path, dry_run=False)
    n = len(result.get('pruned') or [])
    if n == 0:
        skipped = result.get('skipped') or []
        reason = skipped[0].get('reason', 'unknown') if skipped else 'unknown'
        return False, f'Could not delete: {reason}'
    return True, f'Deleted {n} archived item(s) from custody.'


def force_delete_path(path, config_path=None):
    """Archive-first delete for paths normal deletion can't touch (locked,
    in use, permission-denied). Still tries the archive move first --
    identical to archive_path() in the common case -- and only falls back
    to a permanent delete when the move itself fails. Either way, a
    receipt is always logged so there is never a silent, unrecorded delete.
    """
    src = Path(path)
    if not src.exists():
        return False, f'Path not found: {src}'
    cfg = _load_config(config_path)
    ok, msg = archive_path(src, config_path=config_path, reason='shell-force-delete')
    if ok:
        return True, msg

    try:
        size = _dir_size(src) if src.is_dir() else src.stat().st_size
    except OSError:
        size = 0
    try:
        send2trash = None
        if not cfg.get('force_permanent_delete', False):
            try:
                from send2trash import send2trash
            except ImportError:
                send2trash = None
        if send2trash:
            send2trash(str(src))
            dest = 'Recycle Bin'
        elif src.is_dir():
            shutil.rmtree(src)
            dest = 'permanently deleted'
        else:
            src.unlink()
            dest = 'permanently deleted'
    except OSError as e:
        return False, f'Archive failed ({msg}); force delete also failed: {e}'

    entry = {
        'src': str(src),
        'dest': dest,
        'reason': 'shell-force-delete',
        'size': size,
        'when': datetime.now().isoformat(timespec='seconds'),
    }
    cleanup_log_io.append_entries(_log_path(cfg), [entry])
    return True, f'Could not archive ({msg}); force-deleted instead -- {dest}.'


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
