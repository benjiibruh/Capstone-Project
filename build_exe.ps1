$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:DOTNET_CLI_TELEMETRY_OPTOUT='1'
$env:VSCODE_TELEMETRY_LEVEL='off'
$env:VSCMD_SKIP_SENDTELEMETRY='1'
& .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if ($LASTEXITCODE) { throw 'Build dependency installation failed.' }
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name LocalMind --exclude-module PySide6.QtNetwork desktop_entry.py
if ($LASTEXITCODE) { throw 'Executable build failed.' }
