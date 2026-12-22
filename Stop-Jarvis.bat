@echo off
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8766/quit | Out-Null; 'Jarvis stopped.' } catch { 'Jarvis was not running.' }"
timeout /t 2 >nul
