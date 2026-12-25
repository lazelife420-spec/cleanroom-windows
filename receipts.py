#!/usr/bin/env python3
"""Cleanup receipts: a human-readable record written after every clean —
what moved, space freed, and how many days of disk life it bought
(via Disk Foresight). Stored in %LOCALAPPDATA%\\Final Zero\\receipts.

Path helpers and render logic live in receipt_core; this module re-exports
for backward compatibility and owns file I/O (write, read, prune).
"""
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import brand
from receipt_core import paths, render

RECEIPT_DIR = brand.user_data_dir() / 'receipts'
MAX_RECEIPTS = 100
LEGACY_RECEIPT_EXT = paths.LEGACY_RECEIPT_EXT
RECEIPT_EXT = paths.RECEIPT_EXT
RECEIPT_EXTENSIONS = paths.RECEIPT_EXTENSIONS


def _write_unique(directory, stem, text):
    path = directory / f'{stem}{RECEIPT_EXT}'
    while True:
        try:
            with path.open('x', encoding='utf-8') as handle:
                handle.write(text)
            return path
        except FileExistsError:
            path = directory / f'{stem}_{uuid4().hex}{RECEIPT_EXT}'


def list_receipt_files(receipt_dir=None, prefix='receipt'):
    return paths.list_receipt_files(receipt_dir or RECEIPT_DIR, prefix=prefix)


def is_receipt_path(path):
    return paths.is_receipt_path(path)


def format_receipt(moved_entries, days_bought=None, now=None, proof=None, motto=None, *, itemized=False, preview=False):
    return render.format_receipt(
        moved_entries,
        days_bought=days_bought,
        now=now,
        proof=proof,
        motto=motto or brand.APP_MOTTO,
        product_line=brand.PROOF_FOUNDRY_BYLINE,
        itemized=itemized,
        preview=preview,
    )


def write_receipt(moved_entries, days_bought=None, receipt_dir=None, now=None, proof=None):
    """Write a receipt file; prunes old receipts beyond MAX_RECEIPTS.
    Returns the path, or None when there is nothing to record."""
    if not moved_entries:
        return None
    now = now or datetime.now()
    rdir = Path(receipt_dir or RECEIPT_DIR)
    rdir.mkdir(parents=True, exist_ok=True)
    path = _write_unique(rdir, f'receipt_{now.strftime("%Y%m%d_%H%M%S")}',
                         format_receipt(moved_entries, days_bought, now, proof=proof, itemized=True))

    receipts = list_receipt_files(rdir, prefix='receipt')
    for old in receipts[:-MAX_RECEIPTS]:
        try:
            old.unlink()
        except Exception:
            pass
    return path


def latest_receipt(receipt_dir=None):
    receipts = list_receipt_files(receipt_dir, prefix='receipt')
    return receipts[-1] if receipts else None


def read_receipt(path):
    """Load receipt text from disk."""
    return Path(path).read_text(encoding='utf-8')


def format_prune_receipt(pruned_entries, bytes_pruned=None, now=None):
    return render.format_prune_receipt(
        pruned_entries,
        bytes_pruned=bytes_pruned,
        now=now,
        motto=brand.APP_MOTTO,
        product_line=brand.PROOF_FOUNDRY_BYLINE,
    )


def write_prune_receipt(pruned_entries, bytes_pruned=None, receipt_dir=None, now=None):
    if not pruned_entries:
        return None
    now = now or datetime.now()
    rdir = Path(receipt_dir or RECEIPT_DIR)
    rdir.mkdir(parents=True, exist_ok=True)
    path = _write_unique(rdir, f'prune_receipt_{now.strftime("%Y%m%d_%H%M%S")}',
                         format_prune_receipt(pruned_entries, bytes_pruned=bytes_pruned, now=now))
    return path


def format_delete_receipt(deleted_entries, bytes_deleted=None, now=None):
    return render.format_delete_receipt(
        deleted_entries,
        bytes_deleted=bytes_deleted,
        now=now,
        motto=brand.APP_MOTTO,
        product_line=brand.PROOF_FOUNDRY_BYLINE,
    )


def write_delete_receipt(deleted_entries, bytes_deleted=None, receipt_dir=None, now=None):
    """Write a receipt for permanent deletion from the PC."""
    if not deleted_entries:
        return None
    now = now or datetime.now()
    rdir = Path(receipt_dir or RECEIPT_DIR)
    rdir.mkdir(parents=True, exist_ok=True)
    path = _write_unique(rdir, f'pc_delete_receipt_{now.strftime("%Y%m%d_%H%M%S")}',
                         format_delete_receipt(deleted_entries, bytes_deleted=bytes_deleted, now=now))
    return path
