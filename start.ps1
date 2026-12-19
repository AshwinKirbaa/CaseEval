$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
& .venv/Scripts/python.exe scripts/start_local.py
exit $LASTEXITCODE
