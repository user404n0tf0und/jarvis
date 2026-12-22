"""Run by Discord-Bot.bat: asks for the bot token (hidden), saves discord.json, prints the invite link."""
import base64
import getpass
import json
import pathlib
import webbrowser

p = pathlib.Path(__file__).resolve().parent.parent / "discord.json"
d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
tok = getpass.getpass(" Bot token: ").strip()
if not tok:
    print("\n Empty, nothing changed.")
    raise SystemExit
d["token"] = tok
p.write_text(json.dumps(d, indent=2), encoding="utf-8")
print("\n Saved in discord.json (stays on this PC only).")
try:
    part = tok.split(".")[0]
    app_id = base64.b64decode(part + "=" * (-len(part) % 4)).decode()
    # view channels, send messages, read history, connect, speak
    url = f"https://discord.com/oauth2/authorize?client_id={app_id}&scope=bot&permissions=3214336"
    print("\n Invite the bot to your own server with this link (opening now):\n " + url)
    webbrowser.open(url)
except Exception:
    print("\n Couldn't make the invite link. Use OAuth2 > URL Generator in the Developer Portal.")
