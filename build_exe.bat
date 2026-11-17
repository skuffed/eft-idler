@echo off
setlocal
cd /d "%~dp0"
title EFT Idler - build

rem Builds dist\EFT Idler\  - a self-contained folder: EFT Idler.exe plus everything it needs.
rem Also makes dist\EFT-Idler.zip of that folder. Copy the folder (or the zip) to any 64-bit
rem Windows 10/11 PC and run EFT Idler.exe. Nothing needs to be installed there.
rem Needs Python 3.10+ and internet only on the PC where you BUILD.

set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY goto noPython
set "BPY=.buildenv\Scripts\python.exe"

echo [1/4] Preparing build environment...
if not exist "%BPY%" %PY% -m venv .buildenv
if errorlevel 1 goto failed
"%BPY%" -m pip install --disable-pip-version-check -q --only-binary :all: -r requirements.txt pyinstaller
if errorlevel 1 goto failed

echo [2/4] Building the program folder...
if exist "dist\EFT Idler" rmdir /s /q "dist\EFT Idler"
if exist "dist\EFT Idler.exe" del "dist\EFT Idler.exe"
"%BPY%" -m PyInstaller --noconfirm --clean --onedir --windowed --name "EFT Idler" ^
  --distpath dist --workpath "%TEMP%\eft-idler-pyi" --specpath "%TEMP%\eft-idler-pyi" ^
  --icon "%~dp0assets\icon.ico" --add-data "%~dp0assets\icon.ico;assets" ^
  --collect-submodules winrt --collect-binaries winrt ^
  --exclude-module tkinter --exclude-module unittest --exclude-module pydoc --exclude-module test ^
  --exclude-module numpy --exclude-module setuptools --exclude-module pip ^
  main.py
if errorlevel 1 goto failed

echo [3/4] Checking the folder has every DLL it needs...
"%BPY%" tools\check_deps.py "dist\EFT Idler"
if errorlevel 1 goto failed

echo [4/4] Zipping...
if exist "dist\EFT-Idler.zip" del "dist\EFT-Idler.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\EFT Idler' -DestinationPath 'dist\EFT-Idler.zip'"
if errorlevel 1 goto failed

echo.
echo Done:
echo   dist\EFT Idler\      run EFT Idler.exe inside it
echo   dist\EFT-Idler.zip   the same folder, zipped for moving
echo Copy the whole folder (not just the exe) to the other PC.
if /i not "%~1"=="/nopause" pause
exit /b 0

:noPython
echo No usable Python found. Install Python 3.10+ from https://www.python.org/downloads/
pause
exit /b 1

:failed
echo.
echo Build failed. See the messages above.
if /i not "%~1"=="/nopause" pause
exit /b 1
