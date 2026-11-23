# Convenience launcher for Windows PowerShell.
# Usage:  .\run_app.ps1            (uses the venv at D:\cricbuzz_venv by default)
#         .\run_app.ps1 -Python "C:\path\to\python.exe"
param(
    [string]$Python = "D:\cricbuzz_venv\Scripts\python.exe"
)

# Keep NumPy/OpenBLAS to one thread (avoids memory-allocation errors on
# machines with little free memory or a full system drive).
$env:OPENBLAS_NUM_THREADS = "1"

Set-Location -Path $PSScriptRoot
& $Python -m streamlit run main.py
