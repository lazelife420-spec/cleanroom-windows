"""Tests for PC delete receipt formatting."""
from datetime import datetime

from receipt_core.render import format_delete_receipt


def test_format_delete_receipt_includes_header_and_paths():
    entries = [
        {'src': r'C:\Users\X\Downloads\old.zip', 'size': 1024},
        {'path': r'C:\Users\X\Temp\junk.txt', 'size': 512},
    ]
    text = format_delete_receipt(entries, bytes_deleted=1536, now=datetime(2026, 1, 1, 12, 0, 0))
    assert 'CLEANROOM — PC DELETE RECEIPT' in text
    assert 'Items deleted:' in text and '2' in text
    assert 'Bytes deleted:' in text and '1.5KB' in text
    assert 'old.zip' in text
    assert 'junk.txt' in text
    assert 'permanently removed' in text.lower()
