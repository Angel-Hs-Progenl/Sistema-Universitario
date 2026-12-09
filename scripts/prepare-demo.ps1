param([ValidateSet('create','previous','presentation')][string]$Action='create')
$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $workspacePath
& './scripts/start-local.ps1' -Stop
& './scripts/start-db.ps1'
& '.venv/Scripts/python.exe' 'scripts/prepare_demo.py' $Action
if ($LASTEXITCODE -ne 0) { throw 'No se inició la aplicación. Revisa el mensaje anterior; no se borraron bases.' }
& './scripts/start-local.ps1'
