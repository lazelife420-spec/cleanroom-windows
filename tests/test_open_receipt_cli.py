"""CLI --open-receipt entry for shell file association."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_open_receipt_standalone_missing_file():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    assert gui.open_receipt_standalone(str(ROOT / 'does-not-exist.finalzero-receipt')) == 1


def test_open_receipt_standalone_rejects_non_receipt_txt(tmp_path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    random_txt = tmp_path / 'notes.txt'
    random_txt.write_text('hello', encoding='utf-8')
    assert gui.open_receipt_standalone(str(random_txt)) == 2


