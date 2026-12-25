param([string]$PythonExe = 'python')
& (Join-Path $PSScriptRoot 'build_exe.ps1') -PythonExe $PythonExe
