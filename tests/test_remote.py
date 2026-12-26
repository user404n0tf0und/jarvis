"""Remote access: only a login that Cloudflare signed for this address and this person gets in. Run: python tests/test_remote.py"""
import base64
import http.client
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "jarvis"))
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.hashes import SHA256

import remote
import server

HOST, AUD, ME = "jarvis.example.com", "a" * 64, "me@example.com"
good, evil = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
said = []


class A:
    state = "idle"
    submit_text = staticmethod(said.append)


def b(x):
    return base64.urlsafe_b64encode(x if isinstance(x, bytes) else json.dumps(x).encode()).rstrip(b"=").decode()


def token(key=good, alg="RS256", kid="k1", **change):
    d = {"iss": "https://team.cloudflareaccess.com", "aud": [AUD], "exp": time.time() + 600, "nbf": time.time() - 5, "email": ME, **change}
    t = b({"alg": alg, "kid": kid}) + "." + b({k: v for k, v in d.items() if v is not None})
    return t + "." + (b(key.sign(t.encode(), padding.PKCS1v15(), SHA256())) if key else "")


server.A, server.LAST = A, lambda: {"user": "", "reply": "Hello."}
remote.conf = {"host": HOST, "team": "team", "aud": AUD, "email": ME}
remote._keys["k1"], remote._asked = good.public_key(), time.time()
srv = remote.ThreadingHTTPServer(("127.0.0.1", 0), remote.Remote)
remote.threading.Thread(target=srv.serve_forever, daemon=True).start()


def ask(path="/status", t=None, method="GET", body=None, **h):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
    head = {"Host": HOST, **({"Cf-Access-Jwt-Assertion": t} if t else {}), **{k.replace("_", "-"): v for k, v in h.items()}}
    c.request(method, path, body, head)
    r = c.getresponse()
    return r.status, r.read().decode()


mine = token()
t = mine.split(".")
rows = [("good login", ask(t=mine)[0], 200), ("no login", ask()[0], 403), ("rubbish", ask(t="a.b.c")[0], 403), ("signed by somebody else", ask(t=token(evil))[0], 403),
        ("not signed", ask(t=token(None, alg="none"))[0], 403), ("other algorithm", ask(t=token(alg="HS256"))[0], 403), ("unknown key", ask(t=token(kid="zz"))[0], 403),
        ("changed after signing", ask(t=t[0] + "." + b({**json.loads(remote._b64(t[1])), "email": "x@example.com"}) + "." + t[2])[0], 403),
        ("somebody else's e-mail", ask(t=token(email="x@example.com"))[0], 403), ("no e-mail", ask(t=token(email=None))[0], 403), ("too old", ask(t=token(exp=time.time() - 1))[0], 403),
        ("no end date", ask(t=token(exp=None))[0], 403), ("not yet valid", ask(t=token(nbf=time.time() + 900))[0], 403), ("for another app", ask(t=token(aud=["b" * 64]))[0], 403),
        ("other team", ask(t=token(iss="https://evil.cloudflareaccess.com"))[0], 403), ("other address", ask(t=mine, Host="evil.com")[0], 403), ("page without login", ask("/")[0], 403)]
own = {"Origin": "https://" + HOST, "Content_Type": "application/json"}
cmd = json.dumps({"text": "pause"})
rows += [("command", ask("/cmd", mine, "POST", cmd, **own)[0], 200), ("command without login", ask("/cmd", None, "POST", cmd, **own)[0], 403),
         ("command from another site", ask("/cmd", mine, "POST", cmd, **{**own, "Origin": "https://evil.com"})[0], 403), ("command without origin", ask("/cmd", mine, "POST", cmd, Content_Type="application/json")[0], 403),
         ("command as a form", ask("/cmd", mine, "POST", cmd, **{**own, "Content_Type": "text/plain"})[0], 403), ("command by link", ask("/cmd?text=pause", mine)[0], 404), ("too long", ask("/cmd", mine, "POST", "x" * 5000, **own)[0], 403)]
time.sleep(.3)
rows += [("only one command got through", said, ["pause"]),
         ("widget tap runs", '"now": true' in ask("/go?c=pause", mine, Sec_Fetch_Site="none")[1], True), ("link on a site doesn't", '"now": true' in ask("/go?c=pause", mine, Sec_Fetch_Site="cross-site")[1], False),
         ("old browser doesn't", '"now": true' in ask("/go?c=pause", mine)[1], False), ("made up command", '"now": true' in ask("/go?c=shutdown", mine, Sec_Fetch_Site="none")[1], False),
         ("local tools stay closed", ask("/app/pc", mine)[0], 404), ("half filled in", remote.valid({"host": HOST, "team": "team"}), False)]
bad = [r for r in rows if r[1] != r[2]]
for name, got, want in bad:
    print("WRONG", name, got, "instead of", want)
print(f"{len(rows) - len(bad)} of {len(rows)} login checks work")
sys.exit(bool(bad))
