@echo off
title JARVIS - remote access
cd /d "%~dp0"
if not exist venv\Scripts\python.exe ( echo Run Repair.bat first. & pause & exit /b 1 )
echo.
echo  Use Jarvis on your phone, anywhere, on your own domain. The domain has to be on Cloudflare.
echo  The steps are in docs\REMOTE.md. Do step 1 (the login) before step 2 (the tunnel).
start "" "https://github.com/user404n0tf0und/jarvis/blob/main/docs/REMOTE.md"
echo.
echo  Step 3: fill these in. Nothing here is a password.
venv\Scripts\python jarvis\setup_remote.py
echo.
echo  Restart Jarvis now: app, Settings, Restart Jarvis.
pause
