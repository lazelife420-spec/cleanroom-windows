"""Installed scheduling wrappers locate their sibling executable without Python."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Windows PowerShell compatibility wrappers')


@pytest.fixture(scope='module')
def installed_probe(tmp_path_factory):
    install = tmp_path_factory.mktemp('installed Final Zero')
    source = install / 'Probe.cs'
    source.write_text('''using System;
using System.IO;
public class Probe {
    public static int Main(string[] args) {
        File.WriteAllText(Environment.GetEnvironmentVariable("FINALZERO_WRAPPER_PROBE"), string.Join("|", args));
        return 0;
    }
}
''', encoding='utf-8')
    compiler = install / 'compile.ps1'
    compiler.write_text("$ErrorActionPreference='Stop'\n"
                        "Add-Type -TypeDefinition (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Probe.cs') -Raw) "
                        "-OutputAssembly (Join-Path $PSScriptRoot 'FinalZero.exe') -OutputType ConsoleApplication\n", encoding='utf-8')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(compiler)],
                            capture_output=True, text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0, result.stderr
    for name in ('register_task.ps1', 'run_scheduled.ps1'):
        shutil.copyfile(ROOT / name, install / name)
    return install


def invoke(script, args, output):
    env = dict(os.environ, FINALZERO_WRAPPER_PROBE=str(output), FINALZERO_PRUNE_APPLY='1')
    return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), *args],
                          env=env, capture_output=True, text=True, timeout=20,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def test_installed_schedule_shortcut_uses_sibling_executable(installed_probe, tmp_path):
    output = tmp_path / 'arguments.txt'
    result = invoke(installed_probe / 'register_task.ps1', ['-PythonExe', 'no-python-installed'], output)
    assert result.returncode == 0, result.stderr
    assert output.read_text() == '--tab|schedule'


def test_historical_schedule_wrapper_uses_installed_exe_and_never_prunes(installed_probe, tmp_path):
    output = tmp_path / 'arguments.txt'
    config = tmp_path / 'profile with spaces' / 'cleanup_config.yaml'
    result = invoke(installed_probe / 'run_scheduled.ps1',
                    ['-PythonExe', 'no-python-installed', '-Config', str(config), '-Dedupe', '-PruneDays', '1'], output)
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f'--headless-clean|--config|{config}|--dedupe'
    assert 'PruneDays is ignored' in result.stdout


def test_missing_installed_executable_explains_repair_without_invoking_python(tmp_path):
    script = tmp_path / 'register_task.ps1'
    shutil.copyfile(ROOT / script.name, script)
    output = tmp_path / 'arguments.txt'
    result = invoke(script, ['-PythonExe', 'no-python-installed'], output)
    assert result.returncode != 0
    assert 'Repair the installation' in result.stderr
    assert not output.exists()
