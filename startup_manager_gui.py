"""Compatibility entry point. The desktop application is entirely Qt."""
from final_zero.app import main
from receipt_desktop.app import open_receipt_standalone

if __name__ == '__main__':
    raise SystemExit(main())
