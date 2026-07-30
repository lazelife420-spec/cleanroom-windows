"""UI-wiring regression tests for receipt viewer -> RECEIPT bridge.

These tests drive the real Cleanroom receipt viewer to verify the
Open in RECEIPT button is wired correctly and degrades safely when
RECEIPT is unavailable or launching fails. Skipped automatically
when no display is available or in GitHub Actions, since they
instantiate actual CTk widgets.
"""
import os
import sys
import tkinter as tk
from pathlib import Path
from typing import Any

import pytest

tests_dir = Path(__file__).resolve().parent
project_dir = tests_dir.parent
if str(project_dir) not in sys.path:
    sys.path.insert(0, str(project_dir))

import customtkinter as ctk

import receipt_bridge
import ui.receipt_viewer as rv

TEST_RECEIPT_BODY = (
    'Date: 2026-07-29 21:00\n'
    'Items moved: 3\n'
    'Space moved: 1.2MB\n'
    '---\n'
    'proof body\n'
)


def _display_available() -> bool:
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    os.environ.get('GITHUB_ACTIONS') == 'true' or not _display_available(),
    reason='GUI-wiring tests run locally; CI uses the screenshot gate',
)


@pytest.fixture
def root():
    app = ctk.CTk()
    app.withdraw()
    yield app
    try:
        app.destroy()
    except Exception:
        pass


def _receipt_file(tmp_path: Path) -> Path:
    f = tmp_path / 'valid.cleanroom-receipt'
    f.write_text(TEST_RECEIPT_BODY, encoding='utf-8')
    return f


def _buttons(dlg: rv.ReceiptViewerDialog) -> list[tuple[str, Any, Any]]:
    """Return (text, command, widget) for every CTkButton in the modal footer."""
    return [
        (w.cget('text'), w.cget('command'), w)
        for w in dlg._modal.footer.winfo_children()
        if isinstance(w, ctk.CTkButton)
    ]


def _find_button(dlg: rv.ReceiptViewerDialog, label: str):
    for text, _cmd, w in _buttons(dlg):
        if text == label:
            return w
    return None


def _open_receipt_spy(calls: list):
    def _open(p):
        calls.append(p)
        return True, ''
    return _open


def test_open_in_receipt_button_visible_and_calls_bridge(root, monkeypatch, tmp_path):
    """The Open in RECEIPT button appears and passes the absolute receipt path to the bridge."""
    receipt = _receipt_file(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(receipt_bridge, 'is_available', lambda: True)
    monkeypatch.setattr(receipt_bridge, 'open_receipt', _open_receipt_spy(calls))

    dlg = rv.show_receipt(root, TEST_RECEIPT_BODY, receipt_path=str(receipt))
    btn = _find_button(dlg, 'Open in RECEIPT')
    assert btn is not None, 'Open in RECEIPT button should be visible when RECEIPT is available'

    cmd = btn.cget('command')
    assert cmd is not None
    cmd()
    assert len(calls) == 1
    assert Path(calls[0]).resolve() == receipt.resolve()


def test_open_in_receipt_button_hidden_when_unavailable(root, monkeypatch, tmp_path):
    """The external button is absent and the internal viewer remains usable."""
    _receipt_file(tmp_path)
    monkeypatch.setattr(receipt_bridge, 'is_available', lambda: False)

    dlg = rv.show_receipt(
        root, TEST_RECEIPT_BODY, receipt_path=str(tmp_path / 'valid.cleanroom-receipt')
    )
    assert _find_button(dlg, 'Open in RECEIPT') is None
    assert _find_button(dlg, 'Copy Receipt') is not None
    assert _find_button(dlg, 'Close') is not None


def test_failed_external_launch_keeps_viewer_usable(root, monkeypatch, tmp_path):
    """A failed out-of-process launch shows a message but does not destroy the internal viewer."""
    receipt = _receipt_file(tmp_path)
    monkeypatch.setattr(receipt_bridge, 'is_available', lambda: True)
    monkeypatch.setattr(receipt_bridge, 'open_receipt', lambda p: (False, 'launch denied'))
    info_calls: list = []
    monkeypatch.setattr(rv.messagebox, 'showinfo', lambda *a, **k: info_calls.append((a, k)))

    dlg = rv.show_receipt(root, TEST_RECEIPT_BODY, receipt_path=str(receipt))
    btn = _find_button(dlg, 'Open in RECEIPT')
    assert btn is not None

    btn.cget('command')()
    assert len(info_calls) == 1
    title, msg = info_calls[0][0]
    assert 'Open in RECEIPT' in title
    assert 'launch denied' in msg
    assert "still fully available" in msg

    # Modal window must still exist; the internal viewer did not close.
    assert dlg._modal.win.winfo_exists() == 1


def test_internal_viewer_unaffected_when_receipt_uninstalled(root, monkeypatch, tmp_path):
    """Uninstalling RECEIPT removes the external button but leaves every internal control."""
    receipt = _receipt_file(tmp_path)
    monkeypatch.setattr(receipt_bridge, 'is_available', lambda: False)
    monkeypatch.setattr(receipt_bridge, 'open_receipt', lambda p: (False, 'not installed'))

    dlg = rv.show_receipt(root, TEST_RECEIPT_BODY, receipt_path=str(receipt))
    assert _find_button(dlg, 'Open in RECEIPT') is None
    assert _find_button(dlg, 'Copy Receipt') is not None
    assert _find_button(dlg, 'Open Receipt File') is not None
    assert _find_button(dlg, 'Open Receipt Folder') is not None
    assert _find_button(dlg, 'Close') is not None

    tabs = [w for w in dlg._modal.body.winfo_children() if isinstance(w, ctk.CTkTabview)]
    assert len(tabs) == 1, 'Summary and Raw receipt tabs should still be present'


def test_stale_app_paths_hides_external_button(root, monkeypatch, tmp_path):
    """A stale or missing App Paths registration does not expose a broken Open in RECEIPT action."""
    _receipt_file(tmp_path)
    # Simulate a stale registration: _app_paths_exe sees the registry but the exe is gone.
    monkeypatch.setattr(receipt_bridge, '_app_paths_exe', lambda: None)
    # is_available depends on _app_paths_exe returning a real file, so it becomes False.
    monkeypatch.setattr(receipt_bridge, 'is_available', receipt_bridge.is_available)

    dlg = rv.show_receipt(
        root, TEST_RECEIPT_BODY, receipt_path=str(tmp_path / 'valid.cleanroom-receipt')
    )
    assert _find_button(dlg, 'Open in RECEIPT') is None
