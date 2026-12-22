@echo off
title JARVIS - keys
cd /d "%~dp0"
if not exist venv\Scripts\python.exe ( echo Run Repair.bat first. & pause & exit /b 1 )
echo.
echo  Paste your keys (right-click = paste). You will not see anything appear, that is normal.
echo  Only the Groq key is needed. Press Enter to skip the rest or keep a key as it is.
venv\Scripts\python jarvis\setup_keys.py
echo.
echo  Never share your keys. Restart Jarvis now: app, Settings, Restart Jarvis.
pause
