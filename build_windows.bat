@echo off
rem Builds dist\Hearthkeep\Hearthkeep.exe on your own PC (GitHub does this for releases).
cd /d "%~dp0"
py -m pip install --user -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --windowed --name Hearthkeep --icon build\hearthkeep.ico ^
  --distpath dist --workpath pyi-work ^
  --add-data "app;code/app" --add-data "ui;code/ui" ^
  --exclude-module app --collect-all webview --hidden-import hk_deps ^
  Hearthkeep.py
echo.
echo Done. Your app is in dist\Hearthkeep
pause
