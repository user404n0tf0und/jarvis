<#
  JARVIS setup. Run by the installer and by Repair.bat. Safe to run again: it only does what is still missing.
  Downloads come from the makers' own sites and are checked (SHA-256 or digital signature) before they run.
  Works with the Windows PowerShell 5.1 that is built into Windows 10 and 11.
#>
param(
  [string]$Dir = (Split-Path -Parent $PSScriptRoot),
  [string]$City = '',
  [switch]$Skins,       # also install Rainmeter and the NOTFOUND desktop
  [switch]$SkinsOnly
)
$ErrorActionPreference = 'Stop'
# Started from PowerShell 7, this one would inherit its module folder and miss Get-FileHash.
$env:PSModulePath = [Environment]::GetEnvironmentVariable('PSModulePath', 'Machine')
if ($PSVersionTable.PSVersion.Major -le 5) { Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility", "$PSHOME\Modules\Microsoft.PowerShell.Security" }
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Tmp = Join-Path ([IO.Path]::GetTempPath()) 'jarvis-setup'
New-Item -ItemType Directory -Force -Path $Tmp, (Join-Path $Dir 'logs') | Out-Null
$Log = Join-Path $Dir 'logs\setup.log'
$Warnings = New-Object System.Collections.ArrayList

function Say([string]$t) { Write-Output $t; Add-Content -Path $Log -Value ("{0:HH:mm:ss} {1}" -f (Get-Date), $t) -Encoding UTF8 }
function Warn([string]$t) { [void]$Warnings.Add($t); Say "  NOTE: $t" }

function Get-File([string]$Url, [string]$Out, [string]$Sha256) {
  if ($Sha256 -and (Test-Path $Out) -and ((Get-FileHash $Out -Algorithm SHA256).Hash -eq $Sha256)) { return }
  for ($i = 1; $i -le 3; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile "$Out.part"; break }
    catch { if ($i -eq 3) { throw "Could not download $Url. Check your internet and run Repair.bat. ($($_.Exception.Message))" }; Start-Sleep 3 }
  }
  if ($Sha256 -and ((Get-FileHash "$Out.part" -Algorithm SHA256).Hash -ne $Sha256)) {
    Remove-Item "$Out.part" -Force
    throw "The download from $Url is not the file I expected, so I did not use it."
  }
  Move-Item -Force "$Out.part" $Out
}

function Assert-Signed([string]$File, [string]$Who) {
  $s = Get-AuthenticodeSignature $File
  if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike "*$Who*") {
    Remove-Item $File -Force
    throw "$(Split-Path -Leaf $File) is not signed by $Who, so I did not run it."
  }
}

# Native programs write normal messages to stderr. Windows PowerShell would treat those as errors.
function Invoke-Tool([string]$Exe, [string[]]$Arguments) {
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  & $Exe @Arguments 2>&1 | ForEach-Object { $l = "$_"; if ($l.Trim()) { Add-Content -Path $Log -Value "    $l" -Encoding UTF8; if ($l -match '^(ERROR|error:)') { Write-Output "    $l" } } }
  $code = $LASTEXITCODE; $ErrorActionPreference = $old
  $script:ToolExit = $code
}

# A Python counts only when all of it is there. A half-removed one still sits in the registry on many PCs.
function Test-Python([string]$Exe) {
  if (-not $Exe -or -not (Test-Path $Exe)) { return $false }
  try { Invoke-Tool $Exe @('-I', '-c', "import sys, struct, venv, ensurepip, ssl, ctypes, sqlite3; sys.exit(sys.version_info[:2] != (3, 11) or struct.calcsize('P') != 8)") | Out-Null } catch { return $false }
  return $script:ToolExit -eq 0
}

function Find-Python {
  foreach ($root in 'HKCU:\Software\Python\PythonCore\3.11\InstallPath', 'HKLM:\Software\Python\PythonCore\3.11\InstallPath') {
    if (Test-Path $root) {
      $d = "$((Get-Item $root).GetValue(''))"
      if ($d) { $p = Join-Path $d 'python.exe'; if (Test-Python $p) { return $p } }
    }
  }
  return $null
}

# JARVIS brings his own Python in his own folder, so it doesn't matter what is or isn't on this PC.
function Get-OwnPython {
  $home_ = Join-Path $Dir 'python'; $exe = Join-Path $home_ 'python.exe'
  if (Test-Python $exe) { return $exe }
  $f = Join-Path $Tmp 'python.tar.gz'; $out = Join-Path $Tmp 'python-new'
  Get-File 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz' $f '6D08094757F2F7A0DC7BD6F64BDBD4CAB2210C4BA203344CD496B1D506C0379E'
  if (Test-Path $out) { Remove-Item $out -Recurse -Force }
  New-Item -ItemType Directory -Force $out | Out-Null
  Invoke-Tool (Join-Path $env:SystemRoot 'System32\tar.exe') @('-xzf', $f, '-C', $out) | Out-Null
  if ($script:ToolExit -ne 0) { throw 'Unpacking Python did not work.' }
  if (Test-Path $home_) { Remove-Item $home_ -Recurse -Force }
  Move-Item (Join-Path $out 'python') $home_
  if (Test-Python $exe) { return $exe }
  throw 'The Python that comes with JARVIS does not start on this PC. A virus scanner may have stopped it.'
}

function Test-VC {
  $vc = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
  return [bool]($vc -and $vc.Installed -eq 1 -and $vc.Minor -ge 40 -and (Test-Path (Join-Path $env:SystemRoot 'System32\msvcp140.dll')))
}

function Install-VC {
  $f = Join-Path $Tmp 'vc_redist.x64.exe'
  Get-File 'https://aka.ms/vs/17/release/vc_redist.x64.exe' $f
  Assert-Signed $f 'Microsoft Corporation'
  Say '  Windows asks for permission for Visual C++. Click Yes.'
  try {
    $p = Start-Process $f -ArgumentList '/install', '/quiet', '/norestart' -Verb RunAs -Wait -PassThru
    if ($p.ExitCode -eq 3010) { Warn 'Restart your PC once, Visual C++ needs that.' }
    elseif ($p.ExitCode -notin 0, 1638) { Warn "Visual C++ gave error $($p.ExitCode). If Jarvis does not start, install it from https://aka.ms/vs/17/release/vc_redist.x64.exe" }
  } catch { Warn 'Visual C++ was not installed. If Jarvis does not start, install it from https://aka.ms/vs/17/release/vc_redist.x64.exe' }
}

# Which parts don't load, with the reason. Empty = all fine.
function Get-Broken([string]$vpy) {
  $code = @"
import importlib
for m in 'webview clr pystray PIL httpx rapidfuzz numpy av sounddevice soundfile onnxruntime kokoro_onnx faster_whisper spotipy tinytuya keyboard'.split():
    try: importlib.import_module(m)
    except BaseException as e: print('BROKEN ' + m + ': ' + (str(e).strip().splitlines() or [type(e).__name__])[0][:160])
print('CHECKED')
"@
  $t = Join-Path $Tmp 'check.py'; [IO.File]::WriteAllText($t, $code)
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  $o = @(& $vpy $t 2>&1 | ForEach-Object { "$_" }); $ErrorActionPreference = $old
  $o | ForEach-Object { Add-Content -Path $Log -Value "    $_" -Encoding UTF8 }
  if ($o -notcontains 'CHECKED') { return @('BROKEN Python itself: ' + ($o | Select-Object -Last 1)) }
  return @($o | Where-Object { $_ -like 'BROKEN *' })
}

function Install-Jarvis {
  Say '[1/5] Python 3.11'
  $venv = Join-Path $Dir 'venv'; $vpy = Join-Path $venv 'Scripts\python.exe'
  $works = $false; $py = $null
  if (Test-Path $vpy) { Invoke-Tool $vpy @('-c', 'import sys, pip, ssl, ctypes, sqlite3; sys.exit(sys.version_info[:2] != (3, 11))'); $works = $script:ToolExit -eq 0 }
  if ($works) { Say '  Already there.' }
  else {
    try { $py = Get-OwnPython } catch {
      Say "  $($_.Exception.Message) Looking for another Python."
      $py = Find-Python
      if (-not $py) { throw "I could not get Python working: $($_.Exception.Message)" }
    }
    Say "  $py"
  }

  Say '[2/5] Windows parts (Visual C++ and WebView2)'
  if (-not (Test-VC)) { Install-VC }
  $wv = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
  $has = @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$wv", "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$wv") |
    Where-Object { (Get-ItemProperty $_ -ErrorAction SilentlyContinue).pv }
  if (-not $has) {
    $f = Join-Path $Tmp 'MicrosoftEdgeWebview2Setup.exe'
    Get-File 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' $f
    Assert-Signed $f 'Microsoft Corporation'
    Start-Process $f -ArgumentList '/silent', '/install' -Wait
  }

  Say '[3/5] Python packages (a few minutes, about 600 MB on disk)'
  if (-not $works) {
    if (Test-Path $venv) { Remove-Item $venv -Recurse -Force }
    Invoke-Tool $py @('-m', 'venv', $venv)
    if (-not (Test-Path $vpy)) { throw "Could not make the Python environment. See $Log" }
  }
  Invoke-Tool $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '-r', (Join-Path $Dir 'requirements.txt'))
  if ($script:ToolExit -ne 0) {
    Say '  That did not work the first time, trying once more.'
    Start-Sleep 5
    Invoke-Tool $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '-r', (Join-Path $Dir 'requirements.txt'))
  }
  if ($script:ToolExit -ne 0) { throw "Installing the packages did not work. Check your internet and run Repair.bat. Details: $Log" }

  Say '[4/5] Voice and wake word (about 125 MB)'
  $m = Join-Path $Dir 'models'; New-Item -ItemType Directory -Force $m | Out-Null
  $base = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0'
  Get-File "$base/kokoro-v1.0.int8.onnx" (Join-Path $m 'kokoro-v1.0.int8.onnx') '6E742170D309016E5891A994E1CE1559C702A2CCD0075E67EF7157974F6406CB'
  Get-File "$base/voices-v1.0.bin" (Join-Path $m 'voices-v1.0.bin') 'BCA610B8308E8D99F32E6FE4197E7EC01679264EFED0CAC9140FE9C29F1FBF7D'
  Invoke-Tool $vpy @('-c', "import openwakeword.utils as u; u.download_models(model_names=['hey_jarvis'])")
  if ($script:ToolExit -ne 0) { Warn 'The wake word did not download. You can still talk with the right Ctrl key. Repair.bat tries again.' }

  Say '[5/5] Checking that everything loads'
  $broken = @(Get-Broken $vpy)
  if ($broken -match 'DLL load failed|DLL kan niet') {
    Say '  A Windows part is missing, installing Visual C++ again.'
    Install-VC
    $broken = @(Get-Broken $vpy)
  }
  if ($broken.Count) {
    $broken | ForEach-Object { Say "  $_" }
    throw "A part of Jarvis does not load (see the BROKEN lines). Restart your PC and run Repair.bat. Details: $Log"
  }

  $app = Join-Path $Dir 'app.json'
  if ($City -and -not (Test-Path $app)) {
    [IO.File]::WriteAllText($app, (@{ setup_done = $false; home_city = $City } | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
  }
}

# ---------------------------------------------------------------- the NOTFOUND desktop
function Get-RainmeterExe {
  foreach ($r in 'HKLM:\SOFTWARE\Rainmeter', 'HKLM:\SOFTWARE\WOW6432Node\Rainmeter') {
    if (Test-Path $r) { $p = Join-Path "$((Get-Item $r).GetValue(''))" 'Rainmeter.exe'; if (Test-Path $p) { return $p } }
  }
  $p = Join-Path $env:ProgramFiles 'Rainmeter\Rainmeter.exe'
  if (Test-Path $p) { return $p }
  return $null
}

function Get-SkinPath {
  $ini = Join-Path $env:APPDATA 'Rainmeter\Rainmeter.ini'
  if (Test-Path $ini) {
    $m = [regex]::Match([IO.File]::ReadAllText($ini), '(?mi)^SkinPath=(.+?)\s*$')
    if ($m.Success) { return $m.Groups[1].Value }
  }
  return (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Rainmeter\Skins')
}

# Rainmeter files are UTF-16 or UTF-8. Write them back the way they were.
function Edit-Text([string]$File, [scriptblock]$Change) {
  $b = [IO.File]::ReadAllBytes($File)
  $enc = New-Object Text.UTF8Encoding $false
  if ($b.Length -gt 1 -and $b[0] -eq 0xFF -and $b[1] -eq 0xFE) { $enc = [Text.Encoding]::Unicode }
  $t = [IO.File]::ReadAllText($File, $enc)
  [IO.File]::WriteAllText($File, (& $Change $t), $enc)
}

function Set-Var([string]$t, [string]$k, [string]$v) {
  $rx = New-Object Text.RegularExpressions.Regex ("(?m)^" + [regex]::Escape($k) + "=[^\r\n]*")
  $line = "$k=$v"
  if ($rx.IsMatch($t)) { return $rx.Replace($t, { param($m) $line }.GetNewClosure(), 1) }
  return $t.TrimEnd() + "`r`n$line`r`n"
}

function Get-Place([string]$name) {
  try {
    $g = (Invoke-RestMethod -UseBasicParsing "https://geocoding-api.open-meteo.com/v1/search?count=1&name=$([uri]::EscapeDataString($name))").results
    if (-not $g) { return $null }
    $r = @{ Name = $g[0].name; Lat = [double]$g[0].latitude; Lon = [double]$g[0].longitude; Station = '' }
    $st = (Invoke-RestMethod -UseBasicParsing 'https://data.buienradar.nl/2.0/feed/json').actual.stationmeasurements | Where-Object { $_.stationname -and $_.temperature -ne $null }
    $near = $st | Sort-Object { [math]::Pow($_.lat - $r.Lat, 2) + [math]::Pow(($_.lon - $r.Lon) * 0.62, 2) } | Select-Object -First 1
    if ($near) { $r.Station = $near.stationname -replace '^Meetstation ', '' }
    return $r
  } catch { return $null }
}

# Fill the 12 dock places with programs this PC has.
function Set-Dock([string]$skin) {
  $menus = @((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'), (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'))
  $links = @{}
  Get-ChildItem $menus -Recurse -Include *.lnk, *.url -ErrorAction SilentlyContinue | ForEach-Object { if (-not $links[$_.BaseName]) { $links[$_.BaseName] = $_.FullName } }
  $sh = New-Object -ComObject WScript.Shell
  $want = @(
    @('File Explorer', '', 'explorer.exe', ''), @('Brave', 'brave.exe'), @('Google Chrome', 'chrome.exe'), @('Firefox', 'firefox.exe'), @('Microsoft Edge', 'msedge.exe'),
    @('Claude', 'claude.exe'), @('Discord', 'Discord.exe'), @('Spotify', 'Spotify.exe'), @('Steam', 'steam.exe'), @('Counter-Strike 2', 'cs2.exe'), @('Epic Games Launcher', 'EpicGamesLauncher.exe'),
    @('Lunar Client', 'Lunar Client.exe'), @('Minecraft Launcher', 'MinecraftLauncher.exe'), @('Visual Studio Code', 'Code.exe'), @('GitHub Desktop', 'GitHubDesktop.exe'), @('OBS Studio', 'obs64.exe'),
    @('VLC media player', 'vlc.exe'), @('Word', 'WINWORD.EXE'), @('Excel', 'EXCEL.EXE'), @('Task Manager', 'Taskmgr.exe', 'taskmgr.exe', ''), @('Calculator', 'CalculatorApp.exe', 'calc.exe', ''),
    @('Notepad', 'notepad.exe', 'notepad.exe', ''), @('Paint', 'mspaint.exe', 'mspaint.exe', ''), @('Settings', 'SystemSettings.exe', 'explorer.exe', 'ms-settings:'),
    @('Control Panel', '', 'control.exe', ''), @('Command Prompt', 'cmd.exe', 'cmd.exe', ''), @('Snipping Tool', 'SnippingTool.exe', 'explorer.exe', 'ms-screenclip:'), @('Downloads', '', 'explorer.exe', 'shell:Downloads'))
  $slots = @()
  foreach ($w in $want) {
    if ($slots.Count -ge 12) { break }
    if ($w.Count -gt 2 -or $links[$w[0]]) { $slots += , $w }
  }
  $root = Join-Path $skin '@Resources\Dock2'
  New-Item -ItemType Directory -Force $root | Out-Null
  $files = @()
  for ($i = 0; $i -lt 12; $i++) {
    $d = Join-Path $root ('{0:00}' -f ($i + 1)); New-Item -ItemType Directory -Force $d | Out-Null
    Get-ChildItem $d -File | Remove-Item -Force
    $w = $slots[$i]
    if ($links[$w[0]]) { $n = Split-Path -Leaf $links[$w[0]]; Copy-Item $links[$w[0]] $d }
    else { $n = "$($w[0]).lnk"; $l = $sh.CreateShortcut((Join-Path $d $n)); $l.TargetPath = $w[2]; $l.Arguments = $w[3]; $l.Save() }
    $files += $n
  }
  Edit-Text (Join-Path $skin 'Dock\Dock.ini') {
    param($t)
    for ($i = 1; $i -le 12; $i++) {
      $n = $files[$i - 1]; $w = $slots[$i - 1]; $two = '{0:00}' -f $i
      $t = Set-Var $t "App${i}Name" $w[0]
      $action = 'LeftMouseUpAction=["#@#Dock2\' + $two + '\' + $n + '"]'
      $t = [regex]::Replace($t, '(?m)^LeftMouseUpAction=\["#@#Dock2\\' + $two + '\\[^\r\n]*', { param($m) $action }.GetNewClosure())
      $proc = '${1}' + $(if ($w[1]) { $w[1] } else { 'none.exe' })
      $t = [regex]::Replace($t, "(?s)(\[mRun$i\][^\[]*?ProcessName=)[^\r\n]*", $proc)
    }
    return $t
  }
}

function Install-Skins {
  Say '[Desktop 1/3] Rainmeter'
  $rm = Get-RainmeterExe
  if (-not $rm) {
    $f = Join-Path $Tmp 'Rainmeter-5.0.1.exe'
    Get-File 'https://github.com/rainmeter/rainmeter/releases/download/v5.0.1.5402/Rainmeter-5.0.1.exe' $f 'C03D776519863CF9E73A56CBCE4316F34604834F5FE9AF791F2D6946D7C98120'
    Say '  Windows asks for permission for Rainmeter. Click Yes.'
    Start-Process $f -ArgumentList '/S', '/AUTOSTARTUP=1', '/RESTART=0' -Verb RunAs -Wait
    $rm = Get-RainmeterExe
    if (-not $rm) { throw 'Rainmeter was not installed. Get it from https://www.rainmeter.net and run Repair.bat.' }
  }
  if (-not (Test-Path (Join-Path $env:APPDATA 'Rainmeter\Rainmeter.ini'))) { Start-Process $rm; Start-Sleep 5 }   # the first start makes its settings file
  Get-Process Rainmeter -ErrorAction SilentlyContinue | ForEach-Object { & $rm '!Quit' | Out-Null; Start-Sleep 2 }

  Say '[Desktop 2/3] Plugins'
  Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
  $plug = Join-Path $env:APPDATA 'Rainmeter\Plugins'; New-Item -ItemType Directory -Force $plug | Out-Null
  $mp = Join-Path $Tmp 'MediaPlayer.zip'; $ch = Join-Path $Tmp 'Chameleon.zip'
  Get-File 'https://github.com/i2002/RainmeterMediaPlayer/releases/download/v1.4/MediaPlayer_v1.4_static.rmskin' $mp '096317D6A73B9B66342E3860E9BB94439EA872190E8D90FC161A1669BB8DC607'
  Get-File 'https://github.com/socks-the-fox/Chameleon/releases/download/1.6.5/Chameleon.zip' $ch 'FB20BD8BD34250CBD87FF764E86544FB074AF9C4AD257753C9785A484A6EA7E2'
  $inner = Join-Path $Tmp 'Socks.zip'
  Expand-One $ch 'Socks_2.7.5.rmskin' $inner
  if (-not (Test-Path (Join-Path $plug 'MediaPlayer.dll'))) { Expand-One $mp 'Plugins/64bit/MediaPlayer.dll' (Join-Path $plug 'MediaPlayer.dll') }
  if (-not (Test-Path (Join-Path $plug 'Chameleon.dll'))) { Expand-One $inner 'Plugins/64bit/Chameleon.dll' (Join-Path $plug 'Chameleon.dll') }

  Say '[Desktop 3/3] NOTFOUND widgets'
  $skins = Get-SkinPath; $skin = Join-Path $skins 'NOTFOUND'; $set = Join-Path $skin '@Resources\Settings.inc'
  New-Item -ItemType Directory -Force $skins | Out-Null
  $keep = $null
  if (Test-Path $skin) {
    # already there: keep a full copy, and put the user's own settings, dock and notes back after updating
    $keep = Join-Path $Dir ('backup\NOTFOUND-{0:yyyyMMdd-HHmmss}' -f (Get-Date))
    New-Item -ItemType Directory -Force (Split-Path $keep) | Out-Null
    Copy-Item $skin $keep -Recurse
    Say "  Your current widgets are saved in $keep"
  }
  Copy-Item (Join-Path $Dir 'rainmeter\NOTFOUND') $skins -Recurse -Force
  if ($keep) {
    foreach ($r in '@Resources\Settings.inc', '@Resources\Notes.txt', '@Resources\Dock2', '@Resources\Dock', 'Dock\Dock.ini') {
      $from = Join-Path $keep $r
      if (Test-Path $from) { $to = Join-Path $skin $r; if (Test-Path $to) { Remove-Item $to -Recurse -Force }; Copy-Item $from $to -Recurse }
    }
  } else {
    $place = $null
    if ($City) { $place = Get-Place $City; if (-not $place) { Warn "I could not look up the weather for '$City'. The weather widget now shows Rotterdam." } }
    Edit-Text $set {
      param($t)
      $t = Set-Var $t 'AgentName' $env:USERNAME
      $t = Set-Var $t 'PhotoFolder' ([Environment]::GetFolderPath('MyPictures'))
      if ($place) {
        $inv = [Globalization.CultureInfo]::InvariantCulture
        $t = Set-Var $t 'WeatherStation' $place.Name
        if ($place.Station) { $t = Set-Var $t 'WeatherFeed' $place.Station }
        $t = Set-Var $t 'RainLat' $place.Lat.ToString('0.00', $inv)
        $t = Set-Var $t 'RainLon' $place.Lon.ToString('0.00', $inv)
      }
      return $t
    }
    Set-Dock $skin
  }
  # live wallpapers only when Lively is installed
  $lively = @((Join-Path $env:LOCALAPPDATA 'Programs\Lively Wallpaper\Lively.exe'), (Join-Path $env:ProgramFiles 'Lively Wallpaper\Lively.exe')) | Where-Object { Test-Path $_ } | Select-Object -First 1
  $cu = Join-Path $skin '@Resources\Lively\Livelycu.exe'
  if ($lively -and -not (Test-Path $cu)) {
    $z = Join-Path $Tmp 'livelycu.zip'
    Get-File 'https://github.com/lively-community/lively/releases/download/v2.2.1.0/lively_command_utility.zip' $z '877D60382592CD00DB01D13D6406844455FB2670627D10A16EEF4B9C2E57F49F'
    New-Item -ItemType Directory -Force (Split-Path $cu) | Out-Null
    Expand-One $z 'Livelycu.exe' $cu
  }
  Edit-Text $set {
    param($t)
    $t = Set-Var $t 'JarvisDir' $Dir
    if ($lively) { $t = Set-Var $t 'LivelyExe' $lively; $t = Set-Var $t 'LivelyCU' $cu; $t = Set-Var $t 'LiveWallpaper' '1' }
    return $t
  }
  Start-Process $rm; Start-Sleep 4
  & $rm '!RefreshApp' | Out-Null; Start-Sleep 3
  & $rm '!ActivateConfig' 'NOTFOUND\Core' 'Core.ini' | Out-Null
}

function Expand-One([string]$Zip, [string]$Name, [string]$Out) {
  $z = [IO.Compression.ZipFile]::OpenRead($Zip)
  try {
    $e = $z.Entries | Where-Object { $_.FullName -eq $Name } | Select-Object -First 1
    if (-not $e) { throw "$Name is missing in $Zip" }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $Out, $true)
  } finally { $z.Dispose() }
}

if ($env:JARVIS_SETUP_TEST) { return }     # the test loads the functions only
try {
  Say "JARVIS setup, $(Get-Date -Format 'yyyy-MM-dd')"
  if (-not $SkinsOnly) { Install-Jarvis }
  if ($Skins -or $SkinsOnly) {
    try { Install-Skins } catch { Warn "The desktop widgets were not finished: $($_.Exception.Message) Jarvis himself works without them." }
  }
  Say ''
  Say 'Done.'
  foreach ($w in $Warnings) { Say "Remember: $w" }
  exit 0
} catch {
  Say ''
  Say "STOPPED: $($_.Exception.Message)"
  exit 1
} finally {
  Remove-Item $Tmp -Recurse -Force -ErrorAction SilentlyContinue
}
