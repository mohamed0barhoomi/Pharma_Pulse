@echo off
setlocal
title PharmaPulse - database setup
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\pharma-platform"
set "PY=%VENV%\Scripts\python.exe"

echo.
echo   PharmaPulse - database setup
echo   ----------------------------

if not exist "%PY%" (
  echo   Preparing Python. This takes a few minutes, one time only...
  py -3 -m venv "%VENV%" 2>nul || python -m venv "%VENV%"
  if not exist "%PY%" ( echo   Python 3.11 or newer is needed: https://www.python.org/downloads/ & pause & exit /b 1 )
  "%PY%" -m pip install --quiet --upgrade pip
  "%PY%" -m pip install --quiet -r backend\requirements.txt || ( echo   Could not install the Python packages. & pause & exit /b 1 )
)
if not exist ".env" copy /y ".env.example" ".env" >nul

"%PY%" tools\setup_database.py %*
echo.
pause
