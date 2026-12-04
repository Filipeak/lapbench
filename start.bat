@echo off
rem Double-click this file to record laps from Assetto Corsa and open lapbench in your browser.
rem The first time, it sets lapbench up inside this folder, which takes a minute or two.

setlocal
cd /d "%~dp0"

rem Double-clicked inside the ZIP, Windows runs this file on its own from a temporary folder.
if not exist "pyproject.toml" goto not_unzipped

rem Set up already? A setup made before the folder was moved or renamed no longer works,
rem so this sets it up again.
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -c "import lapbench" >nul 2>nul && goto run

:setup
echo Setting up lapbench. This takes a minute or two and only happens once.
echo.

set "PYTHON="
where py >nul 2>nul && set "PYTHON=py -3"
if not defined PYTHON where python >nul 2>nul && set "PYTHON=python"
if not defined PYTHON goto no_python

%PYTHON% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul || goto no_python

%PYTHON% -m venv .venv || goto setup_failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e . || goto setup_failed
echo.

:run
".venv\Scripts\python.exe" -m lapbench start ac
echo.
pause
exit /b

:not_unzipped
echo start.bat has to run from the unzipped lapbench folder.
echo.
echo Right-click lapbench.zip, choose Extract All, then double-click start.bat in the folder
echo that comes out.
echo.
pause
exit /b 1

:no_python
echo lapbench needs Python 3.11 or newer.
echo.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH"
echo in the installer. Then double-click start.bat again.
echo.
pause
exit /b 1

:setup_failed
echo.
echo Setting up lapbench did not work. The messages above say why.
echo Delete the .venv folder in here and double-click start.bat to try again.
echo.
pause
exit /b 1
