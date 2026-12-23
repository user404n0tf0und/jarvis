"""Run by Keys.bat: paste your API keys one by one. Empty = keep the current one. Everything stays in keys.json on this PC."""
import getpass
import json
import pathlib
import re

BASE = pathlib.Path(__file__).resolve().parent.parent
p = BASE / "keys.json"
d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
KEYS = [
    ("groq", "Groq", "https://console.groq.com/keys", "NEEDED, free. Understands and answers you", r"gsk_\w{30,}"),
    ("anthropic", "Claude API", "https://platform.claude.com/settings/keys", "optional, paid. Smarter commands", r"sk-ant-.{20,}"),
    ("gemini", "Google Gemini", "https://aistudio.google.com/apikey", "optional. Builds, and says what is in a picture", r".{30,}"),
    ("openrouter", "OpenRouter", "https://openrouter.ai/keys", "optional. Backup brain", r"sk-or-.{20,}"),
    ("nvidia", "NVIDIA", "https://build.nvidia.com", "optional. Backup brain", r"nvapi-.{20,}"),
    ("spotify_client_id", "Spotify Client ID", "https://developer.spotify.com/dashboard", "optional. Music control, needs Premium", r"[0-9a-fA-F]{32}"),
    ("cloudflare", "Cloudflare Radar", "https://dash.cloudflare.com/profile/api-tokens", "optional. DDoS lines on the globe", r".{30,}"),
    ("virustotal", "VirusTotal", "https://www.virustotal.com/gui/my-apikey", "optional, free. Checks links and files for viruses", r"[0-9a-fA-F]{64}"),
]
print()
for key, name, where, what, rx in KEYS:
    print(f" {name}  ({'set' if d.get(key) else 'empty'})  - {what}")
    print(f"   get it at: {where}")
    while True:
        k = getpass.getpass("   paste it here (Enter = skip): ").strip()
        if not k or re.fullmatch(rx, k):
            break
        print("   That doesn't look right. Copy it again, or press Enter to skip.")
    if k:
        if key == "spotify_client_id" and d.get(key) != k:
            (BASE / ".spotify_token").unlink(missing_ok=True)      # the old login belongs to the old ID
        d[key] = k
        p.write_text(json.dumps(d, indent=2), encoding="utf-8")
        print("   Saved.")
    print()
if d.get("groq"):
    import httpx
    try:
        r = httpx.get("https://api.groq.com/openai/v1/models", headers={"Authorization": "Bearer " + d["groq"]}, timeout=15)
        print(" Groq key works." if r.status_code == 200 else f" Groq refused the key ({r.status_code}). Make a new one and run this again.")
    except httpx.HTTPError:
        print(" Couldn't reach Groq to test the key. Check your internet.")
print(" Set:", ", ".join(n for k, n, *_ in KEYS if d.get(k)) or "nothing yet")
