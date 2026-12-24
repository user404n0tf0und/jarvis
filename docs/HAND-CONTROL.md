# Hand control

Your hand is the mouse. A Raspberry Pi with a camera looks at you, your PC does the thinking. The video stays in your home and is never saved.

## 1. The camera

You need a Raspberry Pi 3 or newer with a Pi camera.

1. Flash **Raspberry Pi OS Lite (64-bit)** with [Raspberry Pi Imager](https://www.raspberrypi.com/software/). Hostname `jarvis-eye`, your own username and password, your Wi-Fi, SSH on.
2. Connect the camera with the Pi off, then turn it on.
3. On your PC: `ssh yourname@jarvis-eye.local`
4. Paste: `curl -fsSL https://raw.githubusercontent.com/user404n0tf0und/jarvis/main/pi/setup.sh | bash`

It ends with an address where you can see the picture. Put the camera near your monitor, 50 to 80 cm from your hand, and have some light in front of you.

## 2. In JARVIS

Settings, Hand control, **Use my hand as the mouse**. You see the picture with the points of your hand on it. Did you pick another hostname? Fill it in under Address of the camera.

Is the picture upside down (and did `jarvis-eye camera` on the Pi not fix it), or does the mouse go left when your hand goes right? Change **How the camera hangs**.

## 3. The gestures

| Do this | It does |
|---|---|
| Hold an open hand still for a second, palm to the camera | Hand control on, or off again |
| Point | Moves the mouse. Move faster to get further |
| Thumb and index finger together | Click. Keep them together and move to drag |
| Thumb and middle finger together, index finger up | Right click |
| Index and middle finger up, move up or down | Scroll |
| Fist | Pause, so you can put your hand somewhere comfortable |
| Wave an open hand sideways, fast | Other window |

Or say "Hand control on" and "Hand control off". After two minutes without a hand it switches off by itself. Your real mouse always wins, and during games it pauses.

## A small screen on the Pi (optional)

For the common 3.5 inch screens that sit on the GPIO pins (ILI9486, 480 x 320). It shows what the camera sees, like a mirror, with a clock on top. On the Pi:

`curl -fsSL https://raw.githubusercontent.com/user404n0tf0und/jarvis/main/pi/screen.sh | bash`

After that you have these commands on the Pi:

| Type | It does |
|---|---|
| `jarvis-eye camera` | Turns the camera picture around, also in JARVIS |
| `jarvis-eye screen` | Turns the screen around |
| `jarvis-eye clock` | Only the clock. The camera sleeps when nothing is looking |
| `jarvis-eye selfie` | Back to the mirror |
| `jarvis-eye log` | What went wrong |

In mirror mode the camera is always on. Remove the screen again by putting ` -s off` behind the install line. A screen that stays white has another chip, this driver doesn't fit then.

## Problems

| Problem | Fix |
|---|---|
| "I can't find the camera" | Is the Pi on, and on the same Wi-Fi? Try its IP address instead of the name. |
| "The camera isn't sending a picture" | Open `http://jarvis-eye.local:8889/cam`. Nothing there? On the Pi: `sudo systemctl restart jarvis-eye` |
| It loses my hand | More light, or closer to the camera. |
| The mouse lags | Use a network cable for the Pi, or stronger Wi-Fi. |
| Nothing happens in one program | Windows doesn't let normal programs control a program that runs as administrator. |
