"""Reviewed leftover folder operations, with explicit permanent deletion."""
from datetime import datetime
from pathlib import Path
import shutil

import cleanup_log_io


def directory_bytes(path):
    """Count regular contents without traversing links or junctions."""
    import os
    total = 0
    for folder, dirs, names in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (p := Path(folder) / name).is_symlink()
                   and not getattr(p, 'is_junction', lambda: False)()]
        for name in names:
            item = Path(folder) / name
            if not item.is_symlink():
                total += item.stat().st_size
    return total


def delete_directories(paths, log_path, *, allowed):
    entries, failed = [], []
    # Validate the entire reviewed batch before starting any recursive operation.
    resolved = []
    for raw in dict.fromkeys(paths):
        path = Path(raw)
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)() or not allowed(path):
            raise ValueError(f'This folder is protected or is a link: {path}')
        resolved.append(path.resolve())
    with cleanup_log_io.ActionJournal(log_path) as journal:
        for path in resolved:
            try:
                if not path.is_dir():
                    raise ValueError('Folder no longer exists.')
                entry = {'src': str(path), 'dest': 'permanently deleted', 'action': 'deleted',
                         'kind': 'directory', 'size': directory_bytes(path), 'reason': 'uninstall-leftover',
                         'when': datetime.now().isoformat()}
                journal.stage(entry)
                shutil.rmtree(path)
                entries.append(entry)
            except (OSError, ValueError) as error:
                failed.append({'target': {'display': str(path)}, 'error': str(error)})
        journal.commit(entries)
    return entries, failed
