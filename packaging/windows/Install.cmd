@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
echo This optional install copies RenderRescue into LocalAppData
echo and adds a Start menu shortcut for your account only.
choice /M "Install RenderRescue"
if errorlevel 2 exit /b 0
"runtime\python.exe" -I -X utf8 install.py
if errorlevel 1 echo Could not install. Check existing files or use Start_RenderRescue.cmd.
pause
popd
