@echo off
setlocal EnableExtensions DisableDelayedExpansion
title RenderRescue - local self-test
pushd "%~dp0" || exit /b 1
set "NoDefaultCurrentDirectoryInExePath=1"
"runtime\python.exe" -I -X utf8 selftest.py
set "status=%ERRORLEVEL%"
if not "%status%"=="0" echo Self-test failed. Check that you extracted the complete archive.
popd
if not "%~1"=="--ci" pause
exit /b %status%
