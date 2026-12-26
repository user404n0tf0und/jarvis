# What is new

## 2.0.3, 2026-12-26

- New, if you want it: use Jarvis on your phone from anywhere, on your own domain with a login in front. Run Remote-Access.bat, the steps are in docs/REMOTE.md. It is off until you set it up.
- One-tap links for a phone widget or shortcut: pause, next song, lights, mute Discord and more.

## 2.0.2, 2026-12-25

- Say "show me where a botnet server is", "find a botnet near Germany" or "show botnets". He flies there and shows what the public security lists know. No AI needed.
- He knows that everything on the globe is public data, so he should refuse a lot less.

## 2.0.1, 2026-12-25

- Fixed: "Python-CFFI error, MemoryError" while Jarvis was talking. Two lines at the same time could damage his memory.
- Using your PC: when the big Gemini model is slow he moves on to the fast one much sooner.
- Using your PC: moving the mouse while he only looks no longer stops him. Esc always does, also while he types.
- He knows he can control your PC. Say "show me that it works" and watch the mouse.
- News and other live questions go to your Claude key when Gemini has reached its limit, about a cent per question. Settings, Brain, to change that or turn it off. The app shows where the answer came from.

## 2.0.0, 2026-12-25

- Control your whole PC by voice: windows, sound, screen, typing, clicking, files and screenshots. All of it works right away, without an AI.
- Say "use my PC to ..." and Jarvis does it himself with the mouse and keyboard. A glowing frame shows what he is doing. Esc, moving the mouse or saying stop ends it.
- He remembers what you tell him. You can see and delete everything in Settings.
- Easy questions get a quick answer, hard ones get more thinking time.
- Much faster speech recognition on your own PC for when Groq does not work. It downloads itself once (490 MB).
- The globe answers questions, watches places for you, gives situation reports and has a war room.
- New home screen, and routines you make by just saying them. Look at Protocols, Everything you can say.
- Fixed: the weather panel on the home screen, and flying to the Netherlands on the globe.

## 1.8.0, 2026-12-25

- Much faster answers: Jarvis starts talking after the first words are ready instead of after the whole answer
- Lines he has said before start instantly
- He notices sooner that you stopped talking
- When Groq refuses your connection he tells you and stops wasting time on it
- Open your app works now

## 1.7.1, 2026-12-24

- What is this? Jarvis no longer thinks forever when Gemini is slow: he switches to a faster model after a few seconds, and tells you what is wrong if that fails too

## 1.7.0, 2026-12-24

- Jarvis, what is this? Hold something up to the camera on your Raspberry Pi and he tells you what it is, or reads what is on it. Needs a free Gemini key

## 1.6.1, 2026-12-24

- Hand control: tell Jarvis if the camera hangs upside down or mirrored
- Guide for a small screen on the Raspberry Pi

## 1.6.0, 2026-12-24

- Hand control: a Raspberry Pi camera looks at your hand and your hand is the mouse. Point, pinch to click, drag, scroll and switch windows
- Hold an open hand still for a second to switch it on or off, or say hand control on
- Live view of what the camera sees in Settings
- Guide: docs/HAND-CONTROL.md on GitHub

## 1.5.1, 2026-12-24

- Camera wall: every camera has a remove button, also the offline ones
- Room for 25 cameras instead of 6. Add the same place again for the next camera there
- Full screen for one camera or the whole wall
- Cameras in London that show an offline card are skipped

## 1.5.0, 2026-12-23

- New Search screen: one bar for your files, Wikipedia, GitHub, papers, books and the web
- Drop in a picture: find copies of it, ask what it is or where it is, and save a clean copy without hidden data
- Check a download for viruses without uploading it
- See if a username is still free on 11 sites
- Check if a password has leaked, without it leaving your PC

## 1.4.0, 2026-12-23

- 29 new layers on the globe: rain radar, clouds, wind, fires, disasters, satellites with their orbits, military planes, buses and trains, news, conflict zones, malware servers and more
- Thousands of extra cameras, collected while you look around
- Wikipedia: he reads the short version, shows the picture and flies you there
- Is this link safe? Copy a link and ask
- Rocket launches, directions, space weather, markets, network tools, a measuring tape and night vision
- Right-click the globe for a file on that place
- Alerts for storms, floods, volcanoes and rocket launches

## 1.3.1, 2026-12-23

- Fixed: many radio stations did not play. Jarvis now fetches the stream himself, understands playlist files, and hides stations that are off the air.
- Fixed: Hellevoetsluis showed up as "kazakshtan", because of a wrong name in the public map data. Names that look wrong are now checked against a second source.
- Fixed: a cockpit that was left open kept asking for the position of its plane, thousands of times. It now asks less often, uses a second source, and closes when the plane is gone.

## 1.3.0, 2026-12-22

- Fixed: about 300 webcams were pinned on the middle of their town. Jarvis now looks up the real spot when you come near, and says so when it is unknown.
- Click a plane to see its route: where it came from, the way ahead, both airports and the landing time.
- New: cockpit view. Follow a real flight live, let Jarvis fly the rest of the route and land, or fly it yourself.

## 1.2.1, 2026-12-22

- Fixed: on a PC without Python, the installer or a project build could stop because Python was missing. JARVIS now brings his own Python.
- Fixed: with an old Visual C++ on the PC, parts of JARVIS did not load. The installer now updates it.
- If something does not load, the installer now says which part and why.

## 1.2.0, 2026-12-22

- Scene songs: nine moments from the Iron Man movies, each with its own song, on the Media screen. Add your own copy of the song, or let it play on Spotify Premium.
- Each scene has a start time, a length, its own phrases, and can start by itself, for example with a double clap or when a build is finished.
- New installations have a new start sound.

## 1.1.0, 2026-12-22

- You can choose your own key or key combination to talk to Jarvis, in Settings under Voice. It works right away.
- Jarvis tells you when there is an update and installs it with one click, in Settings under Updates.

