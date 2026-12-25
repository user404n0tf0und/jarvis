# JARVIS

A voice assistant for Windows with its own app: talk to it, fly around a live globe with 38 layers, watch public cameras, control your whole PC by voice, let him take over the mouse himself, run your lamps and Spotify, give every moment its own movie song, and let it build small projects for you. Comes with the NOTFOUND desktop: an animated Rainmeter suite with an island, a dock and widgets.

![Home screen](docs/img/home.jpg)

## Install

1. Open **[JARVIS-Setup-2.0.0.exe](download/JARVIS-Setup-2.0.0.exe)** and click the download button (the arrow, top right).
2. Run it. Windows shows a blue "Windows protected your PC" screen, because the installer has no paid certificate. Click **More info**, then **Run anyway**.
3. Pick what you want, fill in your city, and wait 5 to 15 minutes.
4. Get one free key at [console.groq.com/keys](https://console.groq.com/keys). JARVIS asks for it in his first steps.
5. Say **"hey Jarvis"**, or tap the right Ctrl key (you can pick another key in Settings).

The full guide, step by step: **[docs/INSTALL.md](docs/INSTALL.md)**
All keys, with links: **[docs/API-KEYS.md](docs/API-KEYS.md)**
What you can say: **[docs/COMMANDS.md](docs/COMMANDS.md)**
Something wrong? **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)**

## What you need

- Windows 11, or 64-bit Windows 10 (version 1903 or newer)
- A microphone, internet, and about 2 GB of free space
- One free Groq key. Everything else is optional.

## What the installer does

| Part | From | When |
|---|---|---|
| Python 3.11, in JARVIS' own folder | github.com (python-build-standalone) | always |
| Visual C++ and WebView2 | microsoft.com | if you don't have them |
| Python packages, exact versions | pypi.org | always, in JARVIS' own folder |
| Voice (Kokoro) and wake word (openWakeWord) | github.com | always |
| Fast speech recognition (Parakeet, 490 MB) | github.com | later, by itself, when Groq can't be used |
| Rainmeter 5.0.1 and two plugins | github.com | only with the NOTFOUND desktop |

Programs are checked before they run: by digital signature, or by a fixed SHA-256 code. Python packages are locked to exact versions. The installer never asks for keys or passwords.

## Private by design

Your keys, lamps, songs, settings and conversation history stay in the JARVIS folder on your PC. `.gitignore` keeps them out of this repository. What you say goes to the AI service you gave a key for. Pictures of your screen only go there when you ask about your screen or let him use your PC, and only after you said yes once.

## Screens

| | |
|---|---|
| ![World](docs/img/world.jpg) | ![Lights](docs/img/lights.jpg) |
| ![Routines](docs/img/protocols.jpg) | ![War room](docs/img/war.jpg) |

The screenshots show test data.

## Build the installer yourself

On Linux: `sudo apt install nsis`, then `installer/build.sh 1.0.0`. On Windows: install [NSIS](https://nsis.sourceforge.io/Download), make a folder `dist`, then run `makensis -DVERSION=1.0.0 installer\jarvis.nsi`.

## Publish an update

1. Put your changes on `main`.
2. Go to [Actions, Installer](../../actions/workflows/release.yml), click **Run workflow**, and fill in a higher version and what is new.
3. Wait about 10 minutes. GitHub builds the installer and tries it on a clean Windows: install, start, update, remove. If anything breaks, nothing goes out and the reason is written at the commit.

After that, everybody with JARVIS installed gets a notification within three hours, with your notes and an **Install update** button. This only works while the repository is public, because the app has no GitHub login.

## Credits

Made by page404notfound with Claude. The code is under the [MIT licence](LICENSE). Other people's work in here keeps its own licence, see [THIRD-PARTY.md](THIRD-PARTY.md). A fan project, not connected to Marvel or Disney.
