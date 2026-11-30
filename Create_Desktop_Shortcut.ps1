$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'dist\LocalMind.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'Build or extract dist\LocalMind.exe first.' }
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path $desktop 'LocalMind.lnk'))
$link.TargetPath = $exe
$link.WorkingDirectory = $PSScriptRoot
$link.IconLocation = "$exe,0"
$link.Save()
Write-Host 'LocalMind is ready on your desktop.'
