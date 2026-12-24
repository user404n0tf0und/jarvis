# What you can say

Start with **"hey Jarvis"**, tap the talk key (**right Ctrl**, or your own choice in Settings), or type in the bar at the bottom of the app. You don't need these exact words. Many also work in Dutch, he answers in English.

## App
- Open mission control / the camera wall / the media deck / history
- Go mini. System check. Hide yourself.

## World
- Open the camera closest to Big Ben. Next camera. Close the camera.
- Open a camera in a big city in China
- Fly to New York. Where is Chernobyl on the map? Zoom out.
- Show me flights over London. Track flight KL1234. (use a real flight number)
- Show earthquakes. Show the undersea cables. Where is the space station?
- Open the DDoS map
- Play radio from Tokyo. Next station. Stop the radio.
- What's happening in the world?

## Music, lamps and PC
- Play some MF DOOM. Pause. Next. Volume to 30.
- Turn the lights purple. Lights off. Brightness 40 percent.
- Open Discord. Move Claude to the other screen. Minimize Spotify.
- Game mode. Next theme.

## Protocols
- Protocol Geeked. Protocol Midnight. Good morning. Game time.
- Make your own in the app: Protocols, **New protocol**.
- Clap twice for the welcome home routine. You can turn that off in Settings.

## Building
- Build me a snake game
- Let Claude build a website for a coffee shop (needs Claude-Code.bat)

Projects go to `Documents\JarvisProjects`.

## Keys in the app
**/** types a command, **Ctrl+1 to 9** switches screens, **F11** is full screen, **Esc** closes things on the globe.

## Scene songs

Nine moments, each with a song from the Iron Man movies: workshop, lab boot, side project, testing a build, launch, boss fight, PvP, warm-up and task done.

JARVIS comes without the music, because you can't just give away other people's songs. On the **Media** screen, click **Add song** at a scene and pick your own copy (MP3, M4A, FLAC, OGG or WAV), or drag the file onto it. It stays on your PC. No file, but Spotify Premium linked? Then the scene plays there, from the same second.

- "Boss fight", "Workshop mode", "Go live", "Mission accomplished", or "Play the boss fight song"
- "Stop the music"

With **Edit** you change the song, the second it starts, how long it plays, what you say, and when it starts by itself: a double clap, a build that starts or is finished, or game mode. Between your quiet hours only the double clap still makes noise. **New scene** adds your own.

## Flights and the cockpit

- "Track flight KL641", or click a plane on the globe. You see where it came from, the way it still has to go, and when it lands.
- "Show me the cockpit of KL641", or "Cockpit view" for the plane you picked. "Close the cockpit" brings you back.

In the cockpit you see real satellite pictures and real mountains, with the light of that moment at that place:

- **Live** follows the plane where it is now. Drag to look around.
- **Fly the route** simulates the rest of the trip and lands on the runway that fits the wind. 10x and 60x speed it up. The real pilots may fly another route or runway.
- **Hands on** is for you: arrows steer (down pulls the nose up), W is more speed, S is less. Leaves out weather, flaps and traffic, so don't use it for a pilot licence.

Not every flight has a known destination, private and military flights mostly don't.

## More layers

All layers sit in groups on the left of the globe. Click one, or say "Show the ..." and "Hide the ...". Add "near Athens" to fly there.

| Group | Layers |
|---|---|
| Air and sea | air traffic, ships, military planes, ports |
| Cameras and radio | cameras, radio stations, news channels |
| Weather | rain radar (last 90 minutes, moving), clouds, wind (now and the next day), air quality, satellite photo of today |
| Nature | earthquakes, fires, disasters |
| Space | satellites, Starlink, military satellites, GPS satellites, the space station, rocket launches |
| News and conflict | news pins, world events, conflict zones, front lines, country risk |
| Cyber | DDoS traffic, malware servers, botnets, internet outages |
| On the ground | buses, trams and trains (zoom in first), nuclear plants, undersea cables |
| Map | night side, 3D mountains, 3D buildings |

The cameras grow by themselves. While the camera layer is on, JARVIS collects the lists of road agencies around the world, starting with where you are looking. The first full round takes a while.

## Tools on the globe

- "Wikipedia black holes", "Look up the Eiffel Tower on Wikipedia"
- "When is the next rocket launch?"
- "Directions from Rotterdam to Amsterdam by bike"
- "Country report on Japan", or right-click anywhere on the globe: country, leader, weather, latest satellite photos
- Copy a link and ask "Is this link safe?" He looks it up without opening it.
- "Show space weather", "Show markets", "Show breaking news"
- "Night vision", "Thermal view", "Normal view"
- The Tools tab also has a measuring tape and network lookups (website, IP address, CVE, MAC address).

Conflict zones and country risk are lists written by the makers of OSIRIS, not live facts. World events and malware servers come from automatic feeds, and those get things wrong now and then.

## The Search screen

Open **Search** in the app, or say "Open search".

- **Everything:** your own files, Wikipedia, GitHub, Stack Overflow, papers and books. Paste a link and you hear if it's safe, and see how the site looked years ago. "Search everywhere for raspberry pi"
- **Picture:** drop one in. Find copies of it with TinEye or Google, ask what it is or which landmark is in it (needs a Gemini key), see what is hidden in the file, and save a clean copy without that. "Reverse image search"
- **File check:** drop in a download. JARVIS sends its fingerprint to VirusTotal, not the file itself (needs a VirusTotal key).
- **Username:** "Is the username page404 free?" Free or taken on 11 sites.
- **Password leak:** "Has my password been leaked?" Type it on the screen. Your password never leaves the page.

There is no face search and nothing that looks people up. That is on purpose.

## Jarvis, what is this?

Hold something up to the camera on your Raspberry Pi and ask "What is this?", "What am I holding?", "What does this say?" or a question about it. JARVIS takes one picture, sends it to Google Gemini (free key needed) and tells you. He doesn't recognise people. Hand control may be off, the camera only has to be [set up](HAND-CONTROL.md).

## Hand control

"Hand control on", "Hand control off". How to set it up and all gestures: [HAND-CONTROL.md](HAND-CONTROL.md)

## The camera wall

Type a place and press **Add**, up to 25 cameras. Add the same place again for the next camera there. The buttons on a camera show it on the globe, make it full screen (double-click works too) or remove it. **Full screen** at the top shows the whole wall, **Esc** goes back.

## World radio

- "Radio from Tokyo", "Next station", "Radio off", or click a purple dot on the globe.

Jarvis tries the stations in the area you look at and hides the ones that are off the air for two days. Some stations only broadcast inside their own country, those disappear too.
