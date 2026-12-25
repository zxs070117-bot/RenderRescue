@echo off
setlocal EnableExtensions DisableDelayedExpansion
title RenderRescue - keep this window open
pushd "%~dp0runtime" || goto error
set "NoDefaultCurrentDirectoryInExePath=1"
"python.exe" -I -X utf8 -m renderrescue gui
if errorlevel 1 goto error
popd
exit /b 0
:error
echo Unable to launch. Extract the complete archive to a local folder.
pause
exit /b 1
