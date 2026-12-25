@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
title RenderRescue
echo.
echo RenderRescue - local Blender frame recovery
echo.
if exist ".venv\Scripts\python.exe" goto launch
where py >nul 2>&1
if not errorlevel 1 goto use_py
where python >nul 2>&1
if not errorlevel 1 goto use_python
echo Python 3.10+ is required. Install it from https://www.python.org/downloads/
echo Then reopen this launcher.
goto failure
:use_py
py -3 -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ needed'" || goto failure
goto confirm_py
:use_python
python -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ needed'" || goto failure
goto confirm_python
:confirm_py
echo First launch: create an isolated .venv and install the project and Python dependencies.
echo This can download Pillow and build tools from PyPI. Existing system Python is unchanged.
choice /M "Continue"
if errorlevel 2 exit /b 0
py -3 -m venv ".venv" || goto failure
goto install
:confirm_python
echo First launch: create an isolated .venv and install the project and Python dependencies.
echo This can download Pillow and build tools from PyPI. Existing system Python is unchanged.
choice /M "Continue"
if errorlevel 2 exit /b 0
python -m venv ".venv" || goto failure
:install
".venv\Scripts\python.exe" -m pip install . || goto failure
:launch
".venv\Scripts\python.exe" -c "import PIL, renderrescue" 2>nul
if errorlevel 1 goto repair_install
".venv\Scripts\python.exe" -m renderrescue gui
if errorlevel 1 goto failure
exit /b 0
:repair_install
echo Installation appears incomplete. Reinstall inside .venv?
choice /M "Continue"
if errorlevel 2 exit /b 0
".venv\Scripts\python.exe" -m pip install . || goto failure
goto launch
:failure
echo.
echo RenderRescue could not launch. Review the message above.
pause
exit /b 1
