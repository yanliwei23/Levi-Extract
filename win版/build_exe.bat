@echo off
chcp 65001 >nul
set "PROJ=%~dp0"
echo Building Levi Extract...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "Levi Extract" ^
  --icon "%PROJ%app.ico" ^
  --paths "%PROJ%src" ^
  --distpath "%PROJ%dist" ^
  --workpath "%PROJ%build" ^
  --specpath "%PROJ%" ^
  --exclude-module PySide6.QtWebEngine ^
  --exclude-module PySide6.QtWebEngineCore ^
  --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtMultimedia ^
  --exclude-module PySide6.QtPdf ^
  --exclude-module PySide6.QtCharts ^
  --exclude-module tkinter ^
  "%PROJ%src\main.py"
echo.
echo Done. EXE is in the dist folder.
pause
