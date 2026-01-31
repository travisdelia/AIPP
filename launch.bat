@echo off
title AIPP - Launch Agent
echo ============================================
echo   AIPP - LLM Pokemon Red Agent - Launcher
echo ============================================
echo.

:: Check for Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Run install.bat first.
    pause
    exit /b 1
)

:: Check ROM exists
if not exist "%~dp0pokemon_red.gb" (
    echo [WARNING] pokemon_red.gb not found in %~dp0
    echo Place your ROM file there or set the ROM_PATH env var.
    echo.
)

:: Prompt for instance count
set /p "COUNT=How many instances to launch? [1]: "
if "%COUNT%"=="" set COUNT=1

:: Validate numeric input
set /a "VALID=%COUNT%" 2>nul
if "%VALID%"=="0" (
    if not "%COUNT%"=="0" (
        echo [ERROR] Invalid number: %COUNT%
        pause
        exit /b 1
    )
)

if %COUNT% LEQ 0 (
    echo [ERROR] Must launch at least 1 instance.
    pause
    exit /b 1
)

echo.
echo Launching %COUNT% instance(s)...
echo.

for /l %%i in (1,1,%COUNT%) do (
    echo   Starting instance %%i of %COUNT%...
    start "AIPP Instance %%i" /D "%~dp0" python main.py
)

echo.
echo All %COUNT% instance(s) launched.
echo Close this window or press any key to exit.
pause >nul
