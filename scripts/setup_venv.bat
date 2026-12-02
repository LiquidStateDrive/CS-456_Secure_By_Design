@echo off
setlocal enabledelayedexpansion

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
set "VENV_DIR=%REPO_ROOT%\.venv"
set "REQ_FILE=%REPO_ROOT%\requirements.txt"

echo Setting up Python virtual environment for Windows...

set "PYTHON_CMD="
py -3 -c "import sys" >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON_CMD=py -3"
) else (
    python -c "import sys" >nul 2>&1
    if %errorlevel%==0 (
        set "PYTHON_CMD=python"
    )
)

if "%PYTHON_CMD%"=="" (
    echo Error: Python 3 was not found. Install Python 3.11+ from https://www.python.org/downloads/windows/
    exit /b 1
)

%PYTHON_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if not %errorlevel%==0 (
    echo Error: Python 3.11+ is required.
    exit /b 1
)

%PYTHON_CMD% -c "import sqlite3" >nul 2>&1
if not %errorlevel%==0 (
    echo Error: Built-in sqlite3 module is missing from your Python installation.
    exit /b 1
)

if not exist "%VENV_DIR%" (
    %PYTHON_CMD% -m venv "%VENV_DIR%"
    if not %errorlevel%==0 (
        echo Error: Failed to create virtual environment at "%VENV_DIR%".
        exit /b 1
    )
) else (
    echo Existing .venv found at "%VENV_DIR%"; reusing it.
)

set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"

if exist "%REQ_FILE%" (
    "%VENV_PYTHON%" -c "import sys; lines = [l.strip() for l in open(r'%REQ_FILE%', encoding='utf-8') if l.strip() and not l.strip().startswith('#')]; sys.exit(0 if lines else 1)"
    if %errorlevel%==0 (
        echo Installing dependencies from requirements.txt...
        "%VENV_PYTHON%" -m pip install --upgrade pip
        if not %errorlevel%==0 exit /b 1
        "%VENV_PYTHON%" -m pip install -r "%REQ_FILE%"
        if not %errorlevel%==0 exit /b 1
    )
)

echo Verifying virtual environment and SQLite...
"%VENV_PYTHON%" -c "import sys, sqlite3; print(f'Python {sys.version.split()[0]} | SQLite {sqlite3.sqlite_version} ({sys.executable})')"
if not %errorlevel%==0 exit /b 1

echo.
echo Setup complete! Activate the virtual environment with:
echo   .venv\Scripts\activate.bat
