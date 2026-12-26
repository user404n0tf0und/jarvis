# Install guide

Plan about 20 minutes, most of it waiting.

## 1. Run the installer

1. Open **[JARVIS-Setup-2.0.2.exe](../download/JARVIS-Setup-2.0.2.exe)** and click the download button (the arrow, top right).
2. Double-click it. On the blue "Windows protected your PC" screen, click **More info**, then **Run anyway**. Windows shows this for every program without a paid certificate.
3. Choose the parts:
   - **JARVIS**: always installed.
   - **NOTFOUND desktop**: Rainmeter widgets, a dock and an animated island. Leave it off if you only want the app.
4. Fill in your city. You can also do that later.
5. Keep the suggested folder, unless you're short on space there.
6. Wait. Windows may ask for permission for **Visual C++** and **Rainmeter**. Click Yes on both.

If it stops with an error, read the last lines in the list. **Repair.bat** in the JARVIS folder tries again and only does what is still missing.

## 2. Get your free Groq key

Without this key JARVIS can't really understand you.

1. Go to [console.groq.com/keys](https://console.groq.com/keys) and make an account.
2. Click **Create API Key**, give it a name, and copy it. It starts with `gsk_`.

You only see it once. Lost it? Just make a new one.

## 3. First start

Open **JARVIS** from your desktop. He asks five things:

1. **City**, for the weather and alerts.
2. **Microphone.** Pick the one you really use. You can also choose the key you tap to talk.
3. **Keys.** Click **Add keys**. A black window opens. Paste your Groq key with a right-click and press Enter. You don't see anything appear, that is normal. Press Enter to skip the others.
4. **Extras:** lamps, Spotify, and starting with Windows.
5. **Start.** JARVIS restarts once.

Then say: *"Hey Jarvis, open the camera closest to Big Ben."*

The first start takes longer, because he downloads his backup speech recognition (about 500 MB). Windows can also ask about the **firewall**. That is for the phone remote, which works on your home Wi-Fi with a PIN. Don't want it? Click Cancel, the rest works fine.

## 4. The NOTFOUND desktop

If you chose it, the widgets appear by themselves.

- **Move widgets:** right-click a widget, **NOTFOUND instellingen** (settings), turn the lock off, drag.
- **Dock:** filled with programs from your Start menu. To change one, replace the shortcut in `Documents\Rainmeter\Skins\NOTFOUND\@Resources\Dock2\01` to `12`, and its line in `Dock\Dock.ini`.
- **Live wallpapers (optional):** install [Lively Wallpaper](https://www.rocksdanister.com/lively/), then run Repair.bat and press Y for the widgets.
- **Game mode:** all widgets hide when a game from the list starts. Add yours in `@Resources\Settings.inc`, at `GameProc1` to `GameProc4`.

Good to know: the widget texts are partly Dutch, and the weather widget uses Buienradar, so it only fits the Netherlands. The weather in the app works everywhere.

## 5. Optional extras

| What | How |
|---|---|
| Spotify, smarter answers, DDoS lines on the globe | [API-KEYS.md](API-KEYS.md) |
| LSC Smart Connect and other Tuya lamps | [API-KEYS.md, part Lamps](API-KEYS.md#lamps-lsc-smart-connect--tuya) |
| Control JARVIS through Discord | run **Discord-Bot.bat** |
| Use JARVIS on your phone, anywhere, on your own domain | [REMOTE.md](REMOTE.md) |
| Let Claude build projects with your Claude plan | run **Claude-Code.bat** |

## Updating

JARVIS tells you when there is an update. Open **Settings**, read what is new, and click **Install update**. He closes, updates himself and comes back.

No notification? Run the newer installer by hand and pick the same folder. Either way your keys, settings, protocols, lamps and dock stay. A copy of your widgets goes to the `backup` folder first.

## Removing

Windows Settings, Apps, JARVIS, Uninstall. It asks whether to delete your keys and settings too. Rainmeter stays, remove it in the same list if you want.

## Installing by hand

Only needed if the installer doesn't work for you.

1. For the widgets, install [Rainmeter](https://www.rainmeter.net/). Python comes by itself.
2. Download this repository (green **Code** button, **Download ZIP**) and unzip it somewhere permanent.
3. Double-click **Repair.bat**.
4. Double-click **Start-Jarvis.bat**.

## All download links

| Program | Link |
|---|---|
| Rainmeter | https://www.rainmeter.net/ |
| Python 3.11 | comes with JARVIS, from https://github.com/astral-sh/python-build-standalone |
| Visual C++ | https://aka.ms/vs/17/release/vc_redist.x64.exe |
| WebView2 | https://developer.microsoft.com/microsoft-edge/webview2/ |
| MediaPlayer plugin | https://github.com/i2002/RainmeterMediaPlayer/releases |
| Chameleon plugin | https://github.com/socks-the-fox/Chameleon/releases |
| Lively Wallpaper (optional) | https://www.rocksdanister.com/lively/ |
| VS Code (optional, shows builds live) | https://code.visualstudio.com/ |
