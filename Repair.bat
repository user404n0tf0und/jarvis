@echo off
title JARVIS - repair
cd /d "%~dp0"
echo.
echo  This installs whatever is missing. Your keys and settings stay.
set SK=
if exist rainmeter\NOTFOUND choice /c YN /m " Also (re)install the NOTFOUND desktop widgets"
if exist rainmeter\NOTFOUND if not errorlevel 2 set SK=-Skins
powershell -NoProfile -ExecutionPolicy Bypass -File installer\setup.ps1 -Dir "%CD%" %SK%
echo.
pause
