"""Run by Remote-Access.bat: writes remote.json. Nothing in it is a password: it only says which login Jarvis has to believe."""
import json

import httpx

import remote


def ask(q, old, clean):
    while True:
        v = clean(input(f"   {q}{f' [{old}]' if old else ''}: ").strip()) or old
        if remote.valid({"host": "a.bc", "team": "a", "aud": "0" * 64, "email": "a@b.cd", FIELD: v}):
            return v
        print("   That doesn't look right. Try again.")


host = lambda v: v.lower().removeprefix("https://").removeprefix("http://").split("/")[0]
old, d = remote.load(), {}
for FIELD, q, clean in [("host", "Your address, like jarvis.example.com", host),
                        ("team", "Your Zero Trust team name (the part before .cloudflareaccess.com)", lambda v: host(v).removesuffix(".cloudflareaccess.com")),
                        ("aud", "The Application Audience (AUD) tag", str.lower), ("email", "The e-mail address you log in with", str.lower)]:
    d[FIELD] = ask(q, old.get(FIELD, ""), clean)
remote.FILE.write_text(json.dumps(d, indent=2), encoding="utf-8")
print("\n   Saved. Checking your address...")
try:
    ok = httpx.get(f"https://{d['team']}.cloudflareaccess.com/cdn-cgi/access/certs", timeout=15)
    print("   Team name: " + ("good." if ok.status_code == 200 and ok.json().get("keys") else "Cloudflare doesn't know it. Check it and run this again."))
    r = httpx.get(f"https://{d['host']}/", timeout=15, follow_redirects=False)
    if r.status_code in (301, 302, 303, 307) and f"{d['team']}.cloudflareaccess.com" in r.headers.get("location", ""):
        print("   Login page: good. Strangers get no further than that.")
    else:
        print(f"   There is NO login page in front of this address (answer {r.status_code}). Do step 1 first. Until then Jarvis refuses everything.")
except (httpx.HTTPError, ValueError) as e:
    print("   Can't reach it yet:", type(e).__name__, "- finish the steps on the website and run this again.")
