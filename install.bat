@echo off
title AIPP - Install Dependencies
echo ============================================
echo   AIPP - LLM Pokemon Red Agent - Installer
echo ============================================
echo.

:: Check for Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not on PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/2] Python found:
python --version
echo.

echo [2/2] Installing dependencies...
pip install pyboy pygame openai Pillow numpy
if errorlevel 1 (
    echo.
    echo [ERROR] pip install failed. Check the output above.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Installation complete!
echo.
echo   To run the agent, use launch.bat
echo ============================================
echo.
pause
