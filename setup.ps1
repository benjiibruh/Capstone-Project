# I install the Python packages in a local environment.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python -m venv .venv
if ($LASTEXITCODE) { throw 'Python environment setup failed.' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'Application dependency installation failed.' }
Write-Host 'Source setup complete. Run run.ps1 to open LocalMind.'
