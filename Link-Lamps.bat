@echo off
title JARVIS - link LSC / Tuya lamps
cd /d "%~dp0"
echo.
echo  Follow docs\API-KEYS.md, part "Lamps", first. Then fill in:
echo    - API Key     = Access ID       (iot.tuya.com, your project, Overview)
echo    - API Secret  = Access Secret
echo    - Device ID   = paste the ID of one lamp (iot.tuya.com, your project, Devices)
echo    - Region      = eu   (Central Europe)
echo    - Last questions (download DP name mappings, poll devices): Y
echo.
venv\Scripts\python -m tinytuya wizard
echo.
if exist devices.json (echo  Done, lamps found. Restart Jarvis in the app: Settings, Restart Jarvis.) else (echo  No lamps found. Check that the lamp works in the Smart Life app and that the app is linked to your project.)
pause
