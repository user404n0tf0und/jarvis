<# Tries the installer the way a user would, on a throwaway Windows machine (used by GitHub Actions).
   Don't run this on your own PC: it removes JARVIS again at the end. #>
param([string]$Exe)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Only for the test machine.' }
$dir = Join-Path $env:LOCALAPPDATA 'JARVIS'
$log = Join-Path $dir 'logs\setup.log'
function Check([string]$what, [bool]$ok) { if ($ok) { "OK    $what" } else { "FAIL  $what"; $script:bad++ } }
function Run([string]$file, [string]$arguments) { $p = Start-Process $file -ArgumentList $arguments -PassThru; if (-not $p.WaitForExit(1500000)) { $p.Kill(); throw "$file took too long" }; return $p.ExitCode }
function Up([string]$u) { try { return (Invoke-WebRequest -UseBasicParsing $u -TimeoutSec 5).StatusCode -eq 200 } catch { return $false } }
$bad = 0

# This machine comes with Python 3.11. Hide it, so the installer has to fetch Python itself, like on a normal PC.
foreach ($r in 'HKCU:\Software\Python\PythonCore\3.11', 'HKLM:\Software\Python\PythonCore\3.11') { if (Test-Path $r) { "hiding $r"; Remove-Item $r -Recurse -Force } }

'== first install'
$code = Run $Exe '/S /CITY=Utrecht'
if (Test-Path $log) { Get-Content $log | Where-Object { $_ -notmatch '^    ' } | Select-Object -Last 45 }
Check "installer ends without an error (code $code)" ($code -eq 0)
Check 'Python environment' (Test-Path "$dir\venv\Scripts\pythonw.exe")
Check 'voice' (Test-Path "$dir\models\kokoro-v1.0.int8.onnx")
Check 'wake word' (@(Get-ChildItem "$dir\venv\Lib\site-packages\openwakeword\resources\models\hey_jarvis*" -ErrorAction SilentlyContinue).Count -gt 0)
Check 'shortcut' (Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'JARVIS.lnk'))
Check 'city is remembered' ((Test-Path "$dir\app.json") -and (Get-Content "$dir\app.json" -Raw) -match 'Utrecht')
Check 'Python was installed by the setup' ((Get-Content "$dir\venv\pyvenv.cfg" -Raw) -match 'Programs.Python.Python311')
Check 'nobody else''s keys' (-not (Test-Path "$dir\keys.json"))

$skin = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Rainmeter\Skins\NOTFOUND'
$set = if (Test-Path "$skin\@Resources\Settings.inc") { Get-Content "$skin\@Resources\Settings.inc" -Raw } else { '' }
Check 'Rainmeter' (Test-Path "$env:ProgramFiles\Rainmeter\Rainmeter.exe")
Check 'Rainmeter plugins' ((Test-Path "$env:APPDATA\Rainmeter\Plugins\MediaPlayer.dll") -and (Test-Path "$env:APPDATA\Rainmeter\Plugins\Chameleon.dll"))
Check 'widgets know where JARVIS is' ($set.Contains("JarvisDir=$dir"))
Check 'widgets have the city' ($set -match 'WeatherStation=Utrecht')
Check '12 dock places' (@(Get-ChildItem "$skin\@Resources\Dock2" -Recurse -File -ErrorAction SilentlyContinue).Count -eq 12)
Check 'Rainmeter runs' ([bool](Get-Process Rainmeter -ErrorAction SilentlyContinue))
$rm = "$env:APPDATA\Rainmeter\Rainmeter.log"; if (Test-Path $rm) { Get-Content $rm | Select-String 'ERRO' | Select-Object -First 8 }

'== start the app'
Start-Process "$dir\venv\Scripts\pythonw.exe" "`"$dir\jarvis\app.py`"" -WorkingDirectory $dir
for ($i = 0; $i -lt 90 -and -not (Up 'http://127.0.0.1:8766/ping'); $i++) { Start-Sleep 2 }
Check 'assistant answers' (Up 'http://127.0.0.1:8766/ping')
Check 'app page' (Up 'http://127.0.0.1:8766/app')
Check 'checks' (Up 'http://127.0.0.1:8766/app/checks')
Check 'settings' (Up 'http://127.0.0.1:8766/app/settings')
Check 'globe page' (Up 'http://127.0.0.1:8766/world')
Check 'globe engine' (Up 'http://127.0.0.1:8766/world/lib/maplibre-gl.mjs')
foreach ($t in @('cams', '"items": ?\[\['), @('ships?lat=59.9&lon=24.9&z=6', '\d{9}'), @('flights?lat=51.9&lon=4.5&z=6', '\[\['), @('quakes', '\[')) {
  $r = ''; for ($i = 0; $i -lt 4 -and $r -notmatch $t[1]; $i++) { try { $r = (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8766/world/$($t[0])" -TimeoutSec 60).Content } catch { $r = "$_" }; if ($r -notmatch $t[1]) { Start-Sleep 5 } }
  # Live services of others can be down, so this informs and doesn't block a release.
  "$(if ($r -match $t[1]) { 'OK   ' } else { 'INFO ' }) live $($t[0].Split('?')[0]): $($r.Length) characters, starts with $($r.Substring(0, [Math]::Min(110, $r.Length)))"
}
Start-Sleep 12
$w = Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -eq 'JARVIS'
Check 'app window is open' ([bool]$w)
Check 'page really runs in the window' ((Test-Path "$dir\cache\app-profile") -and @(Get-Process msedgewebview2 -ErrorAction SilentlyContinue).Count -gt 0)
Check 'app log is clean' (-not ((Test-Path "$dir\logs\app.log") -and (Select-String 'Traceback' "$dir\logs\app.log" -Quiet)))
foreach ($l in 'app.log', 'jarvis.log') { if (Test-Path "$dir\logs\$l") { "-- $l"; Get-Content "$dir\logs\$l" | Select-Object -Last 14 } }

'== update over it'
Set-Content "$dir\keys.json" '{"groq":"keep-me"}'
Set-Content "$dir\cues.json" '{"cues":[],"mine":1}'
$set2 = $set -replace 'AgentName=[^\r\n]*', 'AgentName=MyOwnName'; [IO.File]::WriteAllText("$skin\@Resources\Settings.inc", $set2)
$code = Run $Exe '/S'
Check "update ends without an error (code $code)" ($code -eq 0)
Check 'keys stay' ((Get-Content "$dir\keys.json" -Raw) -match 'keep-me')
Check 'protocols stay' ((Get-Content "$dir\cues.json" -Raw) -match 'mine')
Check 'widget settings stay' ((Get-Content "$skin\@Resources\Settings.inc" -Raw) -match 'AgentName=MyOwnName')
Check 'widget backup' (@(Get-ChildItem "$dir\backup" -Directory -ErrorAction SilentlyContinue).Count -eq 1)

'== remove'
Set-Content "$dir\not-ours.txt" 'x'
$null = Run "$dir\Uninstall.exe" "/S _?=$dir"
Check 'program is gone' (-not (Test-Path "$dir\jarvis") -and -not (Test-Path "$dir\venv"))
Check 'keys are kept unless you say so' (Test-Path "$dir\keys.json")
Check 'other files are left alone' (Test-Path "$dir\not-ours.txt")

if ($bad) { "$bad checks failed"; exit 1 }
'All checks passed.'
exit 0
