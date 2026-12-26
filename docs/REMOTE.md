# JARVIS on your phone, anywhere

At home you don't need this: `Phone-link.txt` has a link that works on your own Wi-Fi.

This puts the same page on your own domain, for example `https://jarvis.example.com`, with a login in front. You need a domain on Cloudflare. Your router stays closed.

**Do the steps in this order.** First the login, then the tunnel. Then there is never a moment that the page stands open.

## 1. The login (Cloudflare Access)

1. Open the [Cloudflare dashboard](https://dash.cloudflare.com), **Zero Trust**, **Access controls**, **Applications**.
2. **Create new application**, **Self-hosted and private**. Add a public hostname: `jarvis` and your domain.
3. Add an access policy: action **Allow**, include **Emails**, and only your own e-mail address. Not "Everyone".
4. Choose a session duration. Longer means logging in less often on your phone.
5. Create it. Open it again with **Edit** and copy the **Application Audience (AUD) Tag** under **Additional settings**.

## 2. The tunnel

1. In the dashboard: **Networking**, **Tunnels**, **Create a tunnel**. Name it `jarvis`.
2. Choose Windows and run the command it shows on the PC where JARVIS runs. That command has a secret in it, so don't share it.
3. On the **Routes** tab: **Add route**, **Published application**. Subdomain `jarvis`, your domain, and as service URL `http://localhost:8769`.

## 3. Tell JARVIS

Run **Remote-Access.bat**, fill in your address, team name, AUD tag and e-mail address, and restart JARVIS. It also checks if the login page is really there.

Now open your address on your phone and log in. In Safari: Share, **Add to Home Screen**, and it looks like an app.

## Good to know

- Your PC has to be on and JARVIS has to run.
- JARVIS checks every request himself. He only believes a login that Cloudflare signed for this address and your e-mail. Without it he refuses, also when the Cloudflare side is set up wrong.
- Whoever gets into your e-mail or your Cloudflare account can control your PC. Turn on two-step login for both.
- `https://jarvis.example.com/go?c=pause` runs one command as soon as you open it from a widget or a shortcut. These work: `pause`, `next`, `music`, `lights_on`, `lights_off`, `lights_red`, `mute`, `game`, `minimize`, `news`, `sitrep`. A link on somebody's website only opens the page, it doesn't run anything.
- To stop it: delete `remote.json` and restart JARVIS, or delete the tunnel.
