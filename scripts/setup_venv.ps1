$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $RepoRoot ".venv"
$ReqFile = Join-Path $RepoRoot "requirements.txt"

Write-Host "Setting up Python virtual environment for Windows..."

$PythonCmd = $null
$PythonPrefixArgs = @()

if (Get-Command py -ErrorAction SilentlyContinue) {
    try {
        & py -3 -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonCmd = "py"
            $PythonPrefixArgs = @("-3")
        }
    } catch {}
}

if (-not $PythonCmd -and (Get-Command python -ErrorAction SilentlyContinue)) {
    try {
        & python -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonCmd = "python"
            $PythonPrefixArgs = @()
        }
    } catch {}
}

if (-not $PythonCmd) {
    Write-Error "Python 3 was not found. Install Python 3.11+ from https://www.python.org/downloads/windows/ (check 'Add python.exe to PATH')."
    exit 1
}

& $PythonCmd @PythonPrefixArgs -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    $Ver = & $PythonCmd @PythonPrefixArgs --version
    Write-Error "Python 3.11+ is required. Found: $Ver"
    exit 1
}

& $PythonCmd @PythonPrefixArgs -c "import sqlite3" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Built-in sqlite3 module is missing from your Python installation."
    exit 1
}

if (-not (Test-Path $VenvDir)) {
    & $PythonCmd @PythonPrefixArgs -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to create virtual environment at $VenvDir"
        exit 1
    }
} else {
    Write-Host "Existing .venv found at $VenvDir; reusing it."
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

$HasRequirements = $false
if (Test-Path $ReqFile) {
    $NonCommentLines = Get-Content $ReqFile | Where-Object { $_.Trim() -ne "" -and -not $_.Trim().StartsWith("#") }
    if ($NonCommentLines.Count -gt 0) {
        $HasRequirements = $true
    }
}

if ($HasRequirements) {
    Write-Host "Installing dependencies from requirements.txt..."
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r $ReqFile
}

Write-Host "Verifying virtual environment and SQLite..."
& $VenvPython -c "import sys, sqlite3; print(f'Python {sys.version.split()[0]} | SQLite {sqlite3.sqlite_version} ({sys.executable})')"

Write-Host ""
Write-Host "Setup complete! Activate the virtual environment with:"
Write-Host "  PowerShell:     .\.venv\Scripts\Activate.ps1"
Write-Host "  Command Prompt: .venv\Scripts\activate.bat"
