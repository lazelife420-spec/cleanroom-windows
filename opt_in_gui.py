"""Compatibility shortcut to Final Zero's native settings."""
from final_zero.app import main

if __name__ == '__main__':
    raise SystemExit(main(['--tab', 'settings']))
