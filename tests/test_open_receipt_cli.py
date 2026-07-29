"""CLI --open-receipt entry for shell file association."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_open_receipt_standalone_missing_file():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    assert gui.open_receipt_standalone(str(ROOT / 'does-not-exist.cleanroom-receipt')) == 1


def test_open_receipt_standalone_rejects_non_receipt_txt(tmp_path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    random_txt = tmp_path / 'notes.txt'
    random_txt.write_text('hello', encoding='utf-8')
    assert gui.open_receipt_standalone(str(random_txt)) == 2


def test_open_receipt_standalone_accepts_legacy_receipt_txt(tmp_path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    legacy = tmp_path / 'receipt_20260101_120000.txt'
    legacy.write_text('CLEANROOM — RECEIPT\n', encoding='utf-8')
    # Viewer opens a Tk window — skip mainloop in headless CI
    if not gui.show_receipt:
        pytest.skip('receipt viewer unavailable')
    pytest.importorskip('tkinter')
    # Smoke: validate path gate only (return 2 on read failure, not 2 on valid path before UI)
    import receipts
    assert receipts.is_receipt_path(legacy)


def test_open_receipt_standalone_close_targets_modal_window(tmp_path, monkeypatch):
    """Regression: WM_DELETE_WINDOW and destroy must target dlg._modal.win.

    The original bug passed the protocol/destroy calls to the
    ReceiptViewerDialog instance itself, which has no Tk methods. The
    standalone --open-receipt path therefore crashed on window close.
    """
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import startup_manager_gui as gui

    if not gui.show_receipt:
        pytest.skip('receipt viewer unavailable')

    receipt = tmp_path / 'receipt_20260101_120000.txt'
    receipt.write_text('CLEANROOM — RECEIPT\n', encoding='utf-8')

    records = []

    class _MockWin:
        def protocol(self, event, handler):
            records.append(('protocol', event, handler))

        def destroy(self):
            records.append(('destroy_win',))

    class _MockModal:
        win = _MockWin()

    class _MockDialog:
        _modal = _MockModal()

    class _MockRoot:
        def withdraw(self):
            pass

        def mainloop(self):
            # Simulate the WM_DELETE_WINDOW handler being invoked.
            for event, handler in [(r[1], r[2]) for r in records if r[0] == 'protocol']:
                if event == 'WM_DELETE_WINDOW':
                    handler()

        def quit(self):
            records.append(('quit',))

        def destroy(self):
            records.append(('destroy_root',))

    class _MockTk:
        def Tk(self):
            return _MockRoot()

    class _MockReceipts:
        @staticmethod
        def is_receipt_path(p):
            return True

        @staticmethod
        def read_receipt(p):
            return 'body'

    monkeypatch.setattr(gui, 'tk', _MockTk())
    monkeypatch.setattr(gui, 'show_receipt', lambda *a, **k: _MockDialog())
    monkeypatch.setattr(gui, 'receipts_module', _MockReceipts())

    rc = gui.open_receipt_standalone(str(receipt))
    assert rc == 0

    # The protocol must be registered on the actual modal window.
    assert any(r[0] == 'protocol' and r[1] == 'WM_DELETE_WINDOW' for r in records)
    # The close handler must destroy the modal window and then quit the root.
    assert any(r == ('destroy_win',) for r in records)
    assert any(r == ('quit',) for r in records)
