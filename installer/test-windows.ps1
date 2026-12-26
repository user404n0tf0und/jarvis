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
# A Visual C++ that says it is ancient, and no Python on the PATH: both happen on normal PCs.
$vck = 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64'; if (Test-Path $vck) { Set-ItemProperty $vck Minor 10 }
$fullPath = $env:PATH; $hostPython = (Get-Command python).Source
$env:PATH = ($env:PATH.Split(';') | Where-Object { $_ -and $_ -notmatch 'python|WindowsApps' -and -not (Test-Path (Join-Path $_ 'py.exe')) }) -join ';'
"python on this PC now: $((Get-Command python, py -ErrorAction SilentlyContinue).Source)"

'== first install'
$code = Run $Exe '/S /CITY=Utrecht'
if (Test-Path $log) { Get-Content $log | Where-Object { $_ -notmatch '^    ' } | Select-Object -Last 45 }
Check "installer ends without an error (code $code)" ($code -eq 0)
Check 'Python environment' (Test-Path "$dir\venv\Scripts\pythonw.exe")
Check 'voice' (Test-Path "$dir\models\kokoro-v1.0.int8.onnx")
Check 'wake word' (@(Get-ChildItem "$dir\venv\Lib\site-packages\openwakeword\resources\models\hey_jarvis*" -ErrorAction SilentlyContinue).Count -gt 0)
Check 'shortcut' (Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'JARVIS.lnk'))
Check 'city is remembered' ((Test-Path "$dir\app.json") -and (Get-Content "$dir\app.json" -Raw) -match 'Utrecht')
Check 'JARVIS has his own Python' ((Test-Path "$dir\python\python.exe") -and (Get-Content "$dir\venv\pyvenv.cfg" -Raw).Contains("$dir\python"))
Check 'Visual C++ was renewed' ((Get-Content $log -Raw) -match 'permission for Visual C\+\+')
$bp = & "$dir\venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'$dir\jarvis'); import builder; print(builder._system_python())" | Select-Object -Last 1
$t1 = & $bp -c "import sys; print('runs', sys.version_info[0])"
Check "builds find a Python: $bp" ($t1 -eq 'runs 3')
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

'== PC control'
Copy-Item "$PSScriptRoot\..\tests" "$dir\tests" -Recurse; Copy-Item "$dir\app.json" "$dir\app.json.keep"
$env:PYTHONUTF8 = '1'; $pc = @(& "$dir\venv\Scripts\python.exe" "$dir\tests\windows_check.py" "$env:TEMP\pc" 2>&1 | ForEach-Object { "$_" }); $pc
Check 'PC control works' ($pc[-1] -eq 'All PC checks passed.')
$pc = @(& "$dir\venv\Scripts\python.exe" "$dir\tests\test_phrases.py" 2>&1 | ForEach-Object { "$_" }); $pc | Select-Object -Last 5
Check 'every phrase in the list works' ($LASTEXITCODE -eq 0)
$pc = @(& "$dir\venv\Scripts\python.exe" "$dir\tests\test_remote.py" 2>&1 | ForEach-Object { "$_" }); $pc | Select-Object -Last 5
Check 'remote access only lets you in' ($LASTEXITCODE -eq 0)
Remove-Item "$dir\tests" -Recurse -Force; Move-Item "$dir\app.json.keep" "$dir\app.json" -Force; Get-Process notepad -ErrorAction SilentlyContinue | Stop-Process -Force

'== start the app'
Start-Process "$dir\venv\Scripts\pythonw.exe" "`"$dir\jarvis\app.py`"" -WorkingDirectory $dir
for ($i = 0; $i -lt 90 -and -not (Up 'http://127.0.0.1:8766/ping'); $i++) { Start-Sleep 2 }
Check 'assistant answers' (Up 'http://127.0.0.1:8766/ping')
Check 'app page' (Up 'http://127.0.0.1:8766/app')
Check 'checks' (Up 'http://127.0.0.1:8766/app/checks')
Check 'settings' (Up 'http://127.0.0.1:8766/app/settings')
Check 'globe page' (Up 'http://127.0.0.1:8766/world')
Check 'globe engine' (Up 'http://127.0.0.1:8766/world/lib/maplibre-gl.mjs')
Check 'cockpit' ((Up 'http://127.0.0.1:8766/world/lib/cockpit.mjs') -and (Up 'http://127.0.0.1:8766/world/data/runways.json'))
foreach ($t in @('cams', '"items": ?\[\['), @('ships?lat=59.9&lon=24.9&z=6', '\d{9}'), @('flights?lat=51.9&lon=4.5&z=6', '\[\['), @('quakes', '\[')) {
  $r = ''; for ($i = 0; $i -lt 4 -and $r -notmatch $t[1]; $i++) { try { $r = (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8766/world/$($t[0])" -TimeoutSec 60).Content } catch { $r = "$_" }; if ($r -notmatch $t[1]) { Start-Sleep 5 } }
  # Live services of others can be down, so this informs and doesn't block a release.
  "$(if ($r -match $t[1]) { 'OK   ' } else { 'INFO ' }) live $($t[0].Split('?')[0]): $($r.Length) characters, starts with $($r.Substring(0, [Math]::Min(110, $r.Length)))"
}

'== scene songs'
$snd = "$dir\sounds\startup.wav"
$r = (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/song-file?id=boss&name=my%20song.wav' -Method Post -ContentType 'application/octet-stream' -InFile $snd).Content; "answer: $r"
Check 'your own song is saved with the scene' ((Test-Path "$dir\songs\boss.wav") -and (Get-Content "$dir\songs.json" -Raw) -match 'my song.wav')
$s = ((Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/songs').Content | ConvertFrom-Json).scenes
Check 'nine scenes, one with a song' ($s.Count -eq 9 -and @($s | Where-Object source -eq 'file').Count -eq 1)
$enc = & "$dir\venv\Scripts\python.exe" -c "import sys,io; sys.path.insert(0, r'$dir\jarvis'); import av,songs; c=av.open(r'$snd'); r=av.AudioResampler(format='flt', layout='stereo', rate=44100); print(sum(x.to_ndarray().size//2 for f in c.decode(c.streams.audio[0]) for x in r.resample(f)))"
Check "the player reads music on this PC ($enc samples)" ([int]$enc -gt 100000)

'== search screen'
$pic = "$env:TEMP\test picture.png"; Add-Type -AssemblyName System.Drawing; $b = New-Object System.Drawing.Bitmap 320, 200; $b.Save($pic); $b.Dispose()
$r = (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/search-image?name=test.png' -Method Post -ContentType 'application/octet-stream' -InFile $pic).Content; "answer: $r"
Check 'a picture is read' ($r -match '320 x 200')
$r = & "$dir\venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'$dir\jarvis'); import search,web; web.open_url=lambda u: print('opens',u); f=open(r'$pic','rb'); d=f.read(); f.seek(0); i=search.picture(f,len(d),'t.png')['id']; print(search.reverse({'id':i,'site':'tineye'})['ok'])"; "answer: $r"
$c = powershell -NoProfile -STA -Command 'Add-Type -AssemblyName System.Windows.Forms; $i = [System.Windows.Forms.Clipboard]::GetImage(); "$($i.Width) x $($i.Height)"'
Check "the picture is on the clipboard ($c)" ($c -eq '320 x 200')

'== hand control'
$r = & "$dir\venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'$dir\jarvis'); import time, numpy as np, hands, hand_track, av; t=hand_track.Tracker(); t.look(np.zeros((480,640,3),'float32')); m=hands.Mouse(); m.u.SetCursorPos(100,100); a=m._at(); m.do(('move',200.0,100.0)); time.sleep(1); b=m._at(); print('moved', b[0]-a[0], b[1]-a[1], 'h264' in av.codecs_available)"; "answer: $r"
$k = "$r" -split ' '
Check 'the hand can move the mouse' ($k[0] -eq 'moved' -and [math]::Abs([int]$k[1] - 200) -le 3 -and [math]::Abs([int]$k[2] - 100) -le 3 -and $k[3] -eq 'True')

'== talk key'
function Post([string]$u, $body) { return (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8766$u" -Method Post -ContentType 'application/json' -Body ($body | ConvertTo-Json) -TimeoutSec 120).Content }
function Press([string]$k) { & "$dir\venv\Scripts\python.exe" -c "import keyboard,time,sys; keyboard.press(sys.argv[1]); time.sleep(.1); keyboard.release(sys.argv[1]); time.sleep(.5)" $k }
$job = Start-Job { (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/hotkey' -Method Post -ContentType 'application/json' -Body '{"do":"record"}').Content }
Start-Sleep 5; Press 'ctrl+shift+f9'
$r = "$(Receive-Job $job -Wait -ErrorAction SilentlyContinue)"; "answer: $r"
Check 'a pressed combination becomes the talk key' ($r -match 'Ctrl \+ Shift \+ F9')
Check 'talk key is saved' ((Get-Content "$dir\config.json" -Raw) -match '"hotkey": "ctrl\+shift\+f9"')
$before = @(Select-String '\[hotkey\] Ctrl' "$dir\logs\jarvis.log").Count
Press 'ctrl+shift+f9'; Press 'f9'
for ($i = 0; $i -lt 15; $i++) { Start-Sleep 1; $n = @(Select-String '\[hotkey\] Ctrl' "$dir\logs\jarvis.log").Count - $before; if ($n) { break } }
Start-Sleep 2; $n = @(Select-String '\[hotkey\] Ctrl' "$dir\logs\jarvis.log").Count - $before
Check "the new key works right away, half of it does not (reacted $n time, after $($i + 1) s)" ($n -eq 1)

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
# The real way: an older copy finds the update, gets clicked, and has to come back by itself. A small web server here plays GitHub.
$ver = [IO.Path]::GetFileNameWithoutExtension($Exe) -replace 'JARVIS-Setup-'
$feed = Join-Path $env:RUNNER_TEMP 'feed'; New-Item -ItemType Directory -Force $feed | Out-Null; Copy-Item $Exe $feed
@{ version = $ver; sha256 = (Get-FileHash $Exe).Hash.ToLower(); notes = @('Test note.') } | ConvertTo-Json | Set-Content "$feed\latest.json"
$web = Start-Process $hostPython -ArgumentList '-m', 'http.server', '8799', '--bind', '127.0.0.1', '--directory', "`"$feed`"" -PassThru -WindowStyle Hidden
function StopJarvis { Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$dir\venv\*" } | Stop-Process -Force; Start-Sleep 3 }
StopJarvis
Set-Content "$dir\.jarvis-install" '0.0.1' -NoNewline
Add-Content "$dir\jarvis\updates.py" '# old file'
Remove-Item (Join-Path ([Environment]::GetFolderPath('Desktop')) 'JARVIS.lnk')
$env:JARVIS_UPDATE_FEED = 'http://127.0.0.1:8799/latest.json'
Start-Process "$dir\venv\Scripts\pythonw.exe" "`"$dir\jarvis\app.py`"" -WorkingDirectory $dir
for ($i = 0; $i -lt 60 -and -not (Up 'http://127.0.0.1:8766/ping'); $i++) { Start-Sleep 2 }
$told = ''; for ($i = 0; $i -lt 30 -and $told -notmatch 'is ready'; $i++) { Start-Sleep 2; $told = (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/alerts').Content }
Check 'tells you there is an update' ($told -match "JARVIS $([regex]::Escape($ver)) is ready")
Check 'notification left no error' (-not (Select-String 'notification:' "$dir\logs\app.log" -Quiet))
$r = try { Post '/app/update' @{ do = 'install' } } catch { "$_" }; "answer: $r"
for ($i = 0; $i -lt 90 -and -not ((Get-Content "$dir\.jarvis-install" -Raw) -eq $ver -and (Get-Content $log | Select-Object -Last 3) -match 'Done\.' -and (Up 'http://127.0.0.1:8766/ping')); $i++) { Start-Sleep 3 }
Check 'update installed itself' ((Get-Content "$dir\.jarvis-install" -Raw) -eq $ver -and -not (Select-String '# old file' "$dir\jarvis\updates.py" -Quiet))
Check 'JARVIS came back by himself' (Up 'http://127.0.0.1:8766/ping')
$t0 = Get-Date; while ((Get-Process 'JARVIS-Setup*' -ErrorAction SilentlyContinue) -and ((Get-Date) - $t0).TotalSeconds -lt 30) { Start-Sleep 1 }
"update window closed after $([int]((Get-Date) - $t0).TotalSeconds) s"
Check 'the update window closed' (-not (Get-Process 'JARVIS-Setup*' -ErrorAction SilentlyContinue))
function AppWindow { return [bool](Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -eq 'JARVIS') }
$t0 = Get-Date; while (-not (AppWindow) -and ((Get-Date) - $t0).TotalSeconds -lt 40) { Start-Sleep 1 }
"window after $([int]((Get-Date) - $t0).TotalSeconds) s"
if (-not (AppWindow)) { Get-Process python, pythonw -ErrorAction SilentlyContinue | Format-Table Id, Path, MainWindowTitle | Out-String; Get-Content "$dir\logs\app.log" | Select-Object -Last 20 }
Check 'the app is open again' (AppWindow)
$s = try { (Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8766/app/settings').Content | ConvertFrom-Json } catch { $null }
Check 'your song stays' ((Test-Path "$dir\songs\boss.wav") -and (Get-Content "$dir\songs.json" -Raw) -match 'my song.wav')
Check 'talk key stays' ($s.hotkey -eq 'Ctrl + Shift + F9')
Check 'city stays' ($s.home_city -eq 'Utrecht')
Check 'a removed desktop shortcut stays removed' (-not (Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'JARVIS.lnk')))
Stop-Process $web -Force
Check 'keys stay' ((Get-Content "$dir\keys.json" -Raw) -match 'keep-me')
Check 'protocols stay' ((Get-Content "$dir\cues.json" -Raw) -match 'mine')
Check 'widget settings stay' ((Get-Content "$skin\@Resources\Settings.inc" -Raw) -match 'AgentName=MyOwnName')
Check 'widget backup' (@(Get-ChildItem "$dir\backup" -Directory -ErrorAction SilentlyContinue).Count -eq 1)

'== remove'
Set-Content "$dir\not-ours.txt" 'x'
$null = Run "$dir\Uninstall.exe" "/S _?=$dir"
Check 'program is gone' (-not (Test-Path "$dir\jarvis") -and -not (Test-Path "$dir\venv") -and -not (Test-Path "$dir\python"))
Check 'keys are kept unless you say so' (Test-Path "$dir\keys.json")
Check 'other files are left alone' (Test-Path "$dir\not-ours.txt")

if ($bad) { "$bad checks failed"; exit 1 }
'All checks passed.'
exit 0
