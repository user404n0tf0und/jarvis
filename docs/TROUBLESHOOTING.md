# Something wrong?

**First try:** restart JARVIS (Settings, Restart Jarvis), then **Repair.bat**. Both leave your settings alone.

| Problem | Fix |
|---|---|
| Something about Python missing | Run the newest installer over it. JARVIS brings his own Python now, you don't need to install one. |
| "DLL load failed", or MSVCP140.dll is missing | Install [Visual C++](https://aka.ms/vs/17/release/vc_redist.x64.exe), restart the PC, run Repair.bat. |
| Installer stopped | Read the last lines, or `logs\setup.log`. Run Repair.bat. |
| "Windows protected your PC" | More info, Run anyway. |
| Virus scanner complains | It can distrust new, unsigned installers. Check that your file has the SHA-256 code in `download/JARVIS-Setup-2.0.2.exe.sha256`. |
| App doesn't open | Look in `logs\app.log`. Missing WebView2? Install it from [Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/). |
| "Jarvis is off" | Click Turn Jarvis on. Still off? Run Debug-Jarvis.bat and read the red text. |
| He doesn't hear me | Settings, Voice, choose your microphone, restart. In Windows: Settings, Privacy, Microphone, allow desktop apps. |
| "Hey Jarvis" doesn't work, the talk key does | Turn on Listen for "hey Jarvis" in Settings, or run Repair.bat. |
| He doesn't understand anything | No or wrong Groq key. Run Keys.bat, it tests the key. |
| Slow answers | Groq's daily limit is used up, or a school or public Wi-Fi or VPN blocks it. |
| "Click 12" or a click by himself does nothing right after Windows starts | The NOTFOUND greeting is still covering the screen and catches the click. Wait until it is gone. "Click Save" does work then. |
| Spotify does nothing | Open Spotify once, needs Premium. Redirect URI must be exactly `http://127.0.0.1:8888/callback`. |
| Lamp not answering | Is it powered, and on the same Wi-Fi as the PC? A lamp that was reset gets a new key: run Link-Lamps.bat again. |
| No camera near a place | Not every city has public cameras. |
| Widgets missing | Start Rainmeter. In its window: NOTFOUND, Core, Core.ini, Load. |
| Weather widget is empty | It uses Buienradar, which covers the Netherlands. |

**Asking for help?** Send `logs\jarvis.log` or `logs\setup.log`, never `keys.json`. The log contains what you said to JARVIS, so read it before you share it.
