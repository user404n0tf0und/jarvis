@echo off
setlocal
title JARVIS - Claude Code
cd /d "%~dp0"
net session >nul 2>&1
if %errorlevel%==0 (
  echo.
  echo  This window runs as administrator. Close it and just double-click the file.
  pause
  exit /b
)
call :find
if defined CLAUDE goto found
echo.
echo  [1/3] Installing Claude Code with the official installer from claude.ai
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://claude.ai/install.ps1 | iex"
call :find
if not defined CLAUDE (
  echo.
  echo  Claude Code was not found. Restart your PC and run this again.
  pause
  exit /b
)
:found
echo.
echo  Found: %CLAUDE%
> claude_path.txt echo %CLAUDE%
echo.
echo  [2/3] Log in with your Claude plan. Pick "Claude account with subscription".
echo        A browser opens: log in and click Authorize. Then come back here.
echo        Already logged in? Type /exit and press Enter.
echo.
set ANTHROPIC_API_KEY=
set ANTHROPIC_AUTH_TOKEN=
"%CLAUDE%"
echo.
echo  [3/3] Test: Claude Code should say OK below
"%CLAUDE%" -p "Reply with exactly: OK, Jarvis can build with Claude."
echo.
echo  Done. Restart Jarvis and say: let Claude build a snake game.
pause
exit /b

:find
set CLAUDE=
for %%P in ("%USERPROFILE%\.local\bin\claude.exe" "%LOCALAPPDATA%\Microsoft\WinGet\Links\claude.exe" "%APPDATA%\npm\claude.cmd") do (
  if not defined CLAUDE if exist %%P set "CLAUDE=%%~P"
)
if not defined CLAUDE for /f "delims=" %%W in ('where claude 2^>nul') do if not defined CLAUDE set "CLAUDE=%%W"
exit /b
