@echo off
setlocal
title Hearthkeep
cd /d "%~dp0"
echo.
echo   Starting Hearthkeep...
echo.

rem ---- Find a real Python 3.10 or newer. Windows' "python" Store shortcut doesn't count.
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto :nopython

echo   Using:
%PY% --version

rem ---- First run: install the window helper
%PY% -c "import webview" >nul 2>&1
if errorlevel 1 (
  echo.
  echo   First run: installing the window helper ^(pywebview^). This takes a minute...
  echo.
  %PY% -m pip install --user --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo.
    echo   The window helper did not install. That's OK, Hearthkeep will open
    echo   in a Microsoft Edge window instead.
  )
)

echo.
echo   Hearthkeep is opening. Keep this window open while you use it.
echo   Closing this window closes Hearthkeep.
echo.
%PY% Hearthkeep.py
if errorlevel 1 (
  echo.
  echo   Hearthkeep stopped because of an error. The details are above, and
  echo   saved in Documents\Hearthkeep\hearthkeep.log
  echo.
  pause
)
exit /b 0

:nopython
echo   Hearthkeep needs Python 3.10 or newer, and it isn't installed yet.
echo.
where winget >nul 2>&1
if errorlevel 1 goto :manual
echo     1  Install Python for me ^(uses Windows' own installer^)
echo     2  Open the Python download page so I can do it myself
echo.
choice /c 12 /n /m "  Press 1 or 2: "
if errorlevel 2 goto :manual
echo.
winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
echo.
echo   Done. Close this window, then double-click Start Hearthkeep again.
echo.
pause
exit /b 0

:manual
start "" "https://www.python.org/downloads/"
echo.
echo   Opening python.org in your browser.
echo     1. Download Python and run the installer.
echo     2. On the first screen, tick "Add python.exe to PATH".
echo     3. Click Install Now.
echo     4. Double-click Start Hearthkeep again.
echo.
pause
exit /b 1
