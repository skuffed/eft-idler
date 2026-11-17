@echo off
setlocal
cd /d "%~dp0"

rem Starts EFT Idler with no console window. The idler asks for administrator rights itself.
rem Options: --no-autostart   --no-admin

rem 1) Preferred: the bundled runtime (runtime\ + libs\), which needs nothing installed.
set "PYW=%~dp0runtime\pythonw.exe"
if exist "%PYW%" if exist "%~dp0libs\dearpygui" goto run

rem 2) Fallback: a Python already installed on this PC. Libraries go into libs\ (not system-wide).
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY goto noPython

%PY% -E -s -c "import sys; sys.path.insert(0, r'%~dp0libs'); import dearpygui, PIL, psutil, winrt.windows.media.ocr, winrt.windows.graphics.imaging, winrt.windows.storage.streams, winrt.windows.globalization" >nul 2>nul
if not errorlevel 1 goto findPyw
echo Installing required packages into the "libs" folder...
%PY% -m pip install --disable-pip-version-check --only-binary :all: --target "%~dp0libs" -r requirements.txt
if errorlevel 1 goto installFailed

:findPyw
set "PYW="
for /f "delims=" %%P in ('%PY% -c "import sys, os; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"') do set "PYW=%%P"
if not exist "%PYW%" goto noPython

:run
start "" "%PYW%" -E -s "%~dp0main.py" %*
exit /b 0

:noPython
echo No bundled runtime and no usable Python were found.
echo.
echo Either copy the whole folder including "runtime" and "libs", or install
echo Python 3.10+ from https://www.python.org/downloads/ and run this again.
echo.
pause
exit /b 1

:installFailed
echo.
echo Package install failed. Check your internet connection and the messages above.
pause
exit /b 1
