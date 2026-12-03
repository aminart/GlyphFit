@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm GlyphFit.spec
echo.
echo L exe est dans le dossier dist : GlyphFit.exe
pause
