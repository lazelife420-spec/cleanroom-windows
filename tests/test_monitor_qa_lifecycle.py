"""The smoke CLI must retain a failed exit through asynchronous Qt shutdown."""
import json
import os
from pathlib import Path
import subprocess
import sys


def test_smoke_failure_keeps_nonzero_exit_after_journal_flush(tmp_path):
    report = tmp_path / 'intentional-failure.json'
    script = '''
import sys
from foundry_monitor.qa import MonitorAcceptance
MonitorAcceptance.start = lambda self: self.finish(RuntimeError('Intentional acceptance failure'))
from foundry_monitor.app import main
raise SystemExit(main(['--smoke-test', sys.argv[1]]))
'''
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    result = subprocess.run([sys.executable, '-c', script, str(report)],
        cwd=Path(__file__).resolve().parents[1], env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding='utf-8'))
    assert not data['ok'] and data['error'] == 'Intentional acceptance failure'
