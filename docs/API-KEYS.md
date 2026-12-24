# Keys

A key is a password that lets JARVIS use a service. **Only Groq is needed.** Limits and prices change, so the links go to the makers' own pages. Checked on 22 December 2026.

Add or change keys with **Keys.bat**, or in the app: Settings, Change keys. They stay in `keys.json` on your PC. **Never share a key, not even in a screenshot.** Shared one by accident? Delete it on the same page and make a new one.

| Service | For | Cost | Get it |
|---|---|---|---|
| **Groq** | understanding speech, answers | free plan | [console.groq.com/keys](https://console.groq.com/keys) |
| Claude API | smarter commands | paid, prepaid credit | [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) |
| Google Gemini | designs and checks builds, says what is in a picture, "what is this?" | see [pricing](https://ai.google.dev/gemini-api/docs/pricing) | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| OpenRouter | backup brain | has free models | [openrouter.ai/keys](https://openrouter.ai/keys) |
| NVIDIA | backup brain | see their site | [build.nvidia.com](https://build.nvidia.com) |
| Spotify | play and control music | needs Premium | [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) |
| Cloudflare Radar | DDoS lines on the globe | free account | [dash.cloudflare.com/profile/api-tokens](https://dash.cloudflare.com/profile/api-tokens) |
| VirusTotal | checking links and files for viruses | free account | [virustotal.com/gui/my-apikey](https://www.virustotal.com/gui/my-apikey) |

The globe itself, all its layers, Wikipedia, cameras, planes, earthquakes, radio and weather need no key.

## Groq (needed)

1. Make an account at [console.groq.com](https://console.groq.com).
2. Go to [API Keys](https://console.groq.com/keys), click **Create API Key**, copy it. It starts with `gsk_`.

The free plan has a daily limit, for example 100 speech requests a day. After that JARVIS uses the slower speech recognition on your own PC. See [your limits](https://console.groq.com/settings/limits).

## Claude API

1. Go to [platform.claude.com](https://platform.claude.com) and add a little credit under Billing.
2. Make a key at [Settings, API keys](https://platform.claude.com/settings/keys). It starts with `sk-ant-`.
3. In the app: Settings, Brain, turn on **Smart commands**.

This is separate from a Claude Pro plan. To build projects with your Pro plan, run **Claude-Code.bat** instead.

## Google Gemini, OpenRouter, NVIDIA

Log in on the link in the table, make a key, paste it. On NVIDIA's site, open any model and click **Get API Key**.

## Spotify

Spotify asks every person to make their own small "app". You need Spotify Premium.

1. Open the [dashboard](https://developer.spotify.com/dashboard) and log in.
2. Click **Create app**. Name and description don't matter.
3. At **Redirect URI**, fill in exactly: `http://127.0.0.1:8888/callback`
4. Tick **Web API**, agree, and save.
5. Copy the **Client ID** from the app's settings. JARVIS doesn't need the Client secret.
6. Paste it with Keys.bat, restart JARVIS, then open Media in the app and click **Link Spotify**.

## Cloudflare Radar

1. Open [API Tokens](https://dash.cloudflare.com/profile/api-tokens) and click **Create Token**.
2. Choose **Create Custom Token**.
3. Permissions: **Account**, **Radar**, **Read**. Continue, create, copy.

## Lamps (LSC Smart Connect / Tuya)

JARVIS talks to the lamps inside your home. Tuya's site is only needed once, to get the lamps' local keys.

1. Put your lamps in the **Smart Life** app (Tuya) and check that they work there.
2. Make an account at [iot.tuya.com](https://iot.tuya.com/). At "Account Type", choose **Skip this step**.
3. Cloud, **Create Cloud Project**. Data center for the Netherlands and Belgium: **Central Europe**. Set up the default APIs, with at least **IoT Core** and **Authorization**.
4. In the project: Devices, **Link App Account**, **Add App Account**. Scan the QR code with the Smart Life app. Your lamps now show up under Devices. No lamps? Try another data center.
5. Run **Link-Lamps.bat**. It asks for the Access ID and Access Secret from the project's Overview page, one Device ID, and region `eu`.
6. Restart JARVIS.

The IoT Core trial runs out after a month. Lamps you already linked keep working. For new lamps you extend it first. Pictures of every step: [TinyTuya setup guide](https://github.com/jasonacox/tinytuya#setup-wizard---getting-local-keys).

## Ships

There is no key for this. The free worldwide source, aisstream.io, stops on 31 December 2026 and gives out no new keys. JARVIS shows ships in the Baltic Sea.
