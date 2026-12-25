"""RECEIPT Desktop — launchable proof viewer entry point.

Usage::

    python -m receipt_desktop.app
    python -m receipt_desktop.app --open C:\\path\\receipt.finalzero-receipt
"""

from __future__ import annotations

import argparse
from pathlib import Path

from receipt_desktop.viewer import ReceiptViewerApp


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog='receipt-desktop',
        description='RECEIPT Desktop — local-only proof viewer',
    )
    p.add_argument(
        '--open', dest='receipt_path',
        help='Path to a .finalzero-receipt or legacy .txt receipt file',
    )
    p.add_argument(
        'positional_path', nargs='?', default=None,
        help='Path to a receipt file (used by file association)',
    )
    return p.parse_args(argv)


def open_receipt_standalone(path: str) -> int:
    """Open a receipt file in the RECEIPT viewer.  Returns exit code."""
    p = Path(path)
    if not p.is_file():
        print(f'RECEIPT: file not found — {path}')
        return 1
    import receipts
    if not receipts.is_receipt_path(p):
        return 2
    return main(['--open', path])


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    receipt_path = args.receipt_path or args.positional_path
    from PySide6.QtWidgets import QApplication
    from final_zero.widgets import apply_theme
    import sys
    app = QApplication.instance() or QApplication([sys.argv[0]])
    apply_theme(app)
    window = ReceiptViewerApp(receipt_path=receipt_path)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
