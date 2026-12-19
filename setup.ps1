$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.venv/Scripts/python.exe')) { py -3.11 -m venv .venv }
& .venv/Scripts/python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& npm.cmd ci --prefix frontend --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:NEXT_TELEMETRY_DISABLED='1'
& npm.cmd run build --prefix frontend
exit $LASTEXITCODE
