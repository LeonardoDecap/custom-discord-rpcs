@echo off
setlocal
cd /d "%~dp0"
echo Custom Discord RPCs - Setup
echo.
where py >nul 2>&1
if not errorlevel 1 (
  py -3.13 -c "import sys, struct; assert struct.calcsize('P') == 8" >nul 2>&1
  if not errorlevel 1 (
    py -3.13 "%~dp0files\scripts\setup.py"
    goto result
  )
)
where python >nul 2>&1
if not errorlevel 1 (
  python -c "import sys, struct; assert sys.version_info[:2] == (3,13) and struct.calcsize('P') == 8" >nul 2>&1
  if not errorlevel 1 (
    python "%~dp0files\scripts\setup.py"
    goto result
  )
)
echo ERROR: 64-bit Python 3.13 is required. Install it from https://www.python.org/downloads/ and run Setup.bat again.
exit /b 1
:result
if errorlevel 1 (
  echo.
  echo Setup failed. Read the error above.
  pause
  exit /b 1
)
echo.
echo Setup complete. Double-click Run.vbs to open Custom Discord RPCs.
exit /b 0
