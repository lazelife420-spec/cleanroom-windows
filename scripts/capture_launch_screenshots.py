"""Capture the real Qt cleaner and activity pages using disposable sample files."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'build' / 'native' / 'screenshots'
    subprocess.run([sys.executable, str(ROOT / 'scripts' / 'native_desktop_gate.py'),
                    '--output', str(output)], cwd=ROOT, check=True)
    target = ROOT / 'assets' / 'screenshots'
    target.mkdir(parents=True, exist_ok=True)
    for source, destination in [('final-zero-qt-cleaner.png', 'final-zero-review.png'),
                                ('final-zero-qt-activity.png', 'final-zero-activity-ledger.png')]:
        shutil.copyfile(output / source, target / destination)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
