@echo off
REM Optional: build the app on your own PC (the GitHub release workflow does this for you).
REM Result: dist\SkyblockTracker\SkyblockTracker.exe, plus installer\SkyblockTracker-Setup.exe if Inno Setup 6 is installed.
cd /d "%~dp0"
python -m venv .venv || goto :err
call .venv\Scripts\activate || goto :err
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :err
pyinstaller --noconfirm --clean --windowed --name SkyblockTracker --icon assets\icon.ico --add-data "assets;assets" --exclude-module numpy --exclude-module PIL --exclude-module lxml --exclude-module tkinter run.py || goto :err
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe
if defined ISCC ("%ISCC%" installer.iss || goto :err) else (echo Inno Setup not found - skipped the installer.)
echo.
echo Done. App: dist\SkyblockTracker\SkyblockTracker.exe
pause
exit /b 0
:err
echo Something failed - scroll up to see the error.
pause
exit /b 1
