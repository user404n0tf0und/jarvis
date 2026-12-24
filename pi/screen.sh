#!/usr/bin/env bash
# Sets up a 3.5 inch screen that sits on the GPIO pins, and shows what the camera sees on it, like a mirror.
#   ... | bash            install
#   ... | bash -s 0       install standing up (0 or 180), lying down is 270 or 90
#   ... | bash -s off     remove it again
# It uses the driver that is already in Raspberry Pi OS. Safe to run again.
set -euo pipefail
say() { printf '\n\033[1;36m%s\033[0m\n' "$*"; }
stop() { printf '\n\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }
RAW=https://raw.githubusercontent.com/user404n0tf0und/jarvis/main/pi

main() {
  local want=${1:-270} conf=/boot/firmware/config.txt
  [[ $want =~ ^(0|90|180|270|off)$ ]] || stop "Use 0, 90, 180, 270 or off."
  [ "$(id -u)" != 0 ] || stop "Run this as your normal user, without sudo."
  [ -f "$conf" ] || stop "I can't find $conf. This needs Raspberry Pi OS Bookworm or newer."
  [ "$want" = off ] || [ -f /boot/firmware/overlays/piscreen.dtbo ] || stop "The screen driver isn't in this system. Run: sudo apt update && sudo apt full-upgrade"

  [ -f "$conf.before-jarvis" ] || sudo cp "$conf" "$conf.before-jarvis"
  sudo sed -i '/^# JARVIS screen, start$/,/^# JARVIS screen, end$/d' "$conf"
  if [ "$want" = off ]; then
    sudo systemctl disable --now jarvis-face 2>/dev/null || true
    sudo rm -f /etc/systemd/system/jarvis-face.service /usr/local/bin/jarvis-eye
    say "The screen is removed. Restart the Pi with: sudo reboot"
    return
  fi

  say "Installing what the screen needs"
  sudo apt-get update -qq
  sudo apt-get install -y -qq ffmpeg python3-pil python3-numpy fonts-dejavu-core fonts-dejavu-extra >/dev/null || stop "The download failed. Is the Pi online?"
  sudo install -d /opt/jarvis-eye
  TMP=$(mktemp -d)
  trap 'rm -rf "$TMP"' EXIT
  curl -fsSL --retry 3 -o "$TMP/face.py" "$RAW/face.py" -o "$TMP/jarvis-eye" "$RAW/jarvis-eye" || stop "The download failed. Run this again."
  python3 -m py_compile "$TMP/face.py" && bash -n "$TMP/jarvis-eye" || stop "The download is damaged. Run this again."
  sudo install -m 755 "$TMP/face.py" /opt/jarvis-eye/face.py
  sudo install -m 755 "$TMP/jarvis-eye" /usr/local/bin/jarvis-eye

  # a new line first, in case the file doesn't end with one
  printf '\n# JARVIS screen, start\n[all]\ndtparam=spi=on\ndtoverlay=piscreen,drm,speed=24000000,rotate=%s\n# JARVIS screen, end\n' "$want" | sudo tee -a "$conf" >/dev/null

  sudo tee /etc/systemd/system/jarvis-face.service >/dev/null <<UNIT
[Unit]
Description=JARVIS face on the small screen
After=jarvis-eye.service

[Service]
User=$USER
SupplementaryGroups=video
# keeps the text of the login screen off the small screen, unless a real monitor is connected
ExecStartPre=+/bin/sh -c 'grep -q "^connected" /sys/class/drm/card*-HDMI*/status 2>/dev/null || for v in /sys/class/vtconsole/vtcon*; do grep -q "frame buffer" \$v/name && echo 0 > \$v/bind; done; true'
ExecStart=/usr/bin/python3 /opt/jarvis-eye/face.py
Restart=always
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable -q jarvis-face

  say "Done. The Pi restarts now, that closes this connection."
  echo "In about a minute you see yourself on the screen."
  echo "Picture upside down? Log in again and type:  jarvis-eye camera"
  echo "Everything upside down? Then it is:          jarvis-eye screen"
  sleep 3
  sudo reboot
}
main "$@"
