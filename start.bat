@echo off
setlocal
title PharmaPulse
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\pharma-platform"
set "PY=%VENV%\Scripts\python.exe"
set "PORT=8000"
if not "%PHARMA_PORT%"=="" set "PORT=%PHARMA_PORT%"

echo.
echo   PharmaPulse - the pulse of your pharmacy
echo   ----------------------------------------

if not exist "%PY%" (
  echo   [1/3] First start: preparing Python. This takes a few minutes, one time only...
  py -3 -m venv "%VENV%" 2>nul || python -m venv "%VENV%"
  if not exist "%PY%" ( echo   Python 3.11 or newer is needed: https://www.python.org/downloads/ & pause & exit /b 1 )
  "%PY%" -m pip install --quiet --upgrade pip
  "%PY%" -m pip install --quiet -r backend\requirements.txt || ( echo   Could not install the Python packages. & pause & exit /b 1 )
) else ( echo   [1/3] Python is ready. )

if not exist "frontend\dist\index.html" (
  echo   [2/3] Building the website, one time only...
  pushd frontend
  if not exist node_modules call npm install --no-fund --no-audit
  call npm run build || ( popd & echo   Could not build the website. Node.js is needed: https://nodejs.org & pause & exit /b 1 )
  popd
) else ( echo   [2/3] Website is ready. )

if not exist ".env" copy /y ".env.example" ".env" >nul

echo   [3/3] Starting on http://localhost:%PORT%  ^(keep this window open; close it to stop^)
echo.
if "%PHARMA_NO_BROWSER%"=="" start "" /b cmd /c "timeout /t 6 /nobreak >nul & start http://localhost:%PORT%"
cd backend
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% --log-level warning
echo.
echo   PharmaPulse stopped. If port %PORT% was busy, close the other program using it and start again.
pause
