@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==================================================
echo   RecallDesk AI - Customer Support That Never Forgets
echo ==================================================
echo.

REM Locate Python 3.11+
set "PYTHON_CMD="
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if !errorlevel! equ 0 (
        set "PYTHON_CMD=python"
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python 3.11 or higher was not found.
    echo Please install Python 3.12 from https://www.python.org/downloads/
    echo Make sure to check "Add python.exe to PATH" during installation.
    pause
    exit /b 1
)

REM Create virtual environment if missing
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python virtual environment...
    "%PYTHON_CMD%" -m venv .venv
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    set "PYTHON_CMD=.venv\Scripts\python.exe"
)

REM Install/verify dependencies
echo [2/3] Checking dependencies...
".venv\Scripts\python.exe" -c "import flask, groq, hindsight_client, hindsight, dotenv" >nul 2>nul
if !errorlevel! neq 0 (
    echo Installing packages from requirements.txt...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

REM Create .env from .env.example if missing
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo.
        echo [NOTICE] Created ".env" from ".env.example".
        echo Please open ".env" in Notepad and add your:
        echo   - GROQ_API_KEY
        echo   - HINDSIGHT_API_KEY
        echo   - HINDSIGHT_BASE_URL
        echo   - HINDSIGHT_BANK_ID
        echo.
    )
)

echo [3/3] Starting RecallDesk AI server...
echo Open your browser to: http://127.0.0.1:5000
echo Press Ctrl+C in this window to stop the server.
echo.
".venv\Scripts\python.exe" app.py
if !errorlevel! neq 0 (
    echo.
    echo [ERROR] Server stopped with an error.
    pause
)
