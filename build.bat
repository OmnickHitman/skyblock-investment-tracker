@echo off
REM One-click build: creates dist\SkyblockTracker\ and (if Inno Setup is installed) installer\SkyblockTracker-Setup.exe
cd /d "%~dp0"

python -m venv .venv || goto :err
call .venv\Scripts\activate || goto :err
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :err
pyinstaller --noconsole --name SkyblockTracker --clean -y skyblock_tracker.py || goto :err

set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe

if defined ISCC (
  "%ISCC%" installer.iss || goto :err
  echo.
  echo DONE! Your installer is: installer\SkyblockTracker-Setup.exe
) else (
  echo.
  echo App built: dist\SkyblockTracker\SkyblockTracker.exe
  echo To make the installer, install Inno Setup from https://jrsoftware.org/isdl.php and run build.bat again.
)
pause
exit /b 0

:err
echo.
echo Something failed - scroll up to see the error.
pause
exit /b 1
