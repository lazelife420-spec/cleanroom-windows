"""Collision-safe file moves shared by cleanup and restore.

Reserve the destination exclusively before moving. Second-resolution names
are not unique, and shutil.move otherwise overwrites an existing file.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4


def move_file(source, directory, *, name=None, before_move=None) -> Path:
    source, directory = Path(source), Path(directory)
    if source.is_symlink() or not source.is_file():
        raise ValueError(f'Expected a regular file: {source}')
    directory.mkdir(parents=True, exist_ok=True)
    filename = name or source.name
    if Path(filename).name != filename:
        raise ValueError('Destination name must be a filename.')
    stem, suffix = Path(filename).stem, Path(filename).suffix
    while True:
        target = directory / filename
        try:
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            break
        except FileExistsError:
            filename = f'{stem}.{uuid4().hex}{suffix}'
    try:
        if before_move is not None:
            before_move(target)
        shutil.move(str(source), str(target))
    except BaseException:
        # shutil.move only removes the source after a successful copy. If
        # the source is gone, preserve the destination for recovery.
        if source.exists():
            target.unlink(missing_ok=True)
        raise
    return target


def move_directory(source, directory, *, before_move=None) -> Path:
    """Move into an exclusively owned capsule, including cross-volume moves.

    shutil.move treats an existing directory as a container, so a normal
    filename reservation cannot safely reserve a directory destination.
    """
    source, directory = Path(source), Path(directory)
    if source.is_symlink() or getattr(source, 'is_junction', lambda: False)() or not source.is_dir():
        raise ValueError(f'Expected a regular directory: {source}')
    if directory.resolve() == source.resolve() or source.resolve() in directory.resolve().parents:
        raise ValueError('The archive destination cannot be inside the directory being moved.')
    directory.mkdir(parents=True, exist_ok=True)
    capsule = Path(tempfile.mkdtemp(prefix='.final-zero-', dir=directory))
    target = capsule / f'{uuid4().hex}_{source.name}'
    try:
        if before_move:
            before_move(target)
        shutil.move(str(source), str(target))
    except BaseException:
        if not target.exists():
            capsule.rmdir()
        raise
    return target
