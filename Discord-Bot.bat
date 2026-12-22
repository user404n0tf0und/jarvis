@echo off
title JARVIS - Discord bot
cd /d "%~dp0"
echo.
echo  [1/3] Installing the Discord part
venv\Scripts\python -m pip install --quiet --disable-pip-version-check "discord.py[voice]" || ( echo  That did not work. Check your internet. & pause & exit /b 1 )
echo  [2/3] Make your bot (once, 2 minutes):
echo    1. On the page that opens: New Application, name it Jarvis
echo    2. Left menu "Bot": turn on "Message Content Intent", Save Changes
echo    3. Click "Reset Token", then Copy
start "" "https://discord.com/developers/applications"
echo  [3/3] Paste the token (right-click = paste). You will not see anything appear.
venv\Scripts\python jarvis\setup_discord.py
echo.
echo  Restart Jarvis, then the bot sends you a message. Never share the token.
pause
