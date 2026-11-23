# Run every quality check (Windows PowerShell).
# Usage:  .\run_tests.ps1
#
# 1. ruff      - PEP 8 style + docstrings
# 2. pytest    - unit, database, ETL and Streamlit page tests
#                (uses a throwaway database in .test_data\ - your real data is not touched,
#                 and no real API calls are made)
param(
    [string]$Python = "$PSScriptRoot\.venv\Scripts\python.exe"
)

$env:OPENBLAS_NUM_THREADS = "1"
# Keep temporary files inside the project folder.
$env:TMP = "$PSScriptRoot\.test_data\tmp"
$env:TEMP = $env:TMP
New-Item -ItemType Directory -Force -Path $env:TMP | Out-Null

Set-Location -Path $PSScriptRoot
Write-Host "== ruff ==" -ForegroundColor Cyan
& $Python -m ruff check .
$lint = $LASTEXITCODE
Write-Host "== pytest ==" -ForegroundColor Cyan
& $Python -m pytest -p no:cacheprovider
$tests = $LASTEXITCODE
if ($lint -eq 0 -and $tests -eq 0) {
    Write-Host "All checks passed." -ForegroundColor Green
    exit 0
}
Write-Host "Some checks failed (ruff exit $lint, pytest exit $tests)." -ForegroundColor Red
exit 1
