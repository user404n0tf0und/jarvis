#!/usr/bin/env bash
# Turns a Raspberry Pi with a camera into the eye of JARVIS.
# It installs MediaMTX (MIT), a small video streamer, and starts it with the Pi. Safe to run again.
set -euo pipefail
VERSION=v1.21.3
SHA256=27f038237cb5f77a724f6afc58eca2798f2bc4edf9989895631a80eeb41a4fe2
say() { printf '\n\033[1;36m%s\033[0m\n' "$*"; }
stop() { printf '\n\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

main() {
  [ "$(dpkg --print-architecture 2>/dev/null)" = arm64 ] || stop "This needs the 64-bit Raspberry Pi OS. Flash the card again and pick a 64-bit version."
  [ "$(id -u)" != 0 ] || stop "Run this as your normal user, without sudo."
  command -v curl >/dev/null || stop "curl is missing. Run: sudo apt install curl"

  say "Looking for the camera"
  sudo systemctl stop jarvis-eye 2>/dev/null || true
  local tool cams
  tool=$(command -v rpicam-hello || command -v libcamera-hello || true)
  if [ -z "$tool" ]; then
    sudo apt-get update -qq
    sudo apt-get install -y rpicam-apps-lite || stop "I couldn't install the camera tools. Use Raspberry Pi OS Bookworm or newer."
    tool=$(command -v rpicam-hello || true)
    [ -n "$tool" ] || stop "The camera tools don't work on this system."
  fi
  cams=$("$tool" --list-cameras 2>&1 || true)
  grep -Eq '^ *[0-9]+ *: ' <<<"$cams" || stop "No camera found. Turn the Pi off (sudo poweroff), push the ribbon cable in straight on both ends, close the clips, and run this again."
  grep -E '^ *[0-9]+ *: ' <<<"$cams"

  say "Installing the video streamer"
  TMP=$(mktemp -d)
  trap 'rm -rf "$TMP"' EXIT
  curl -fL --retry 3 --progress-bar -o "$TMP/m.tar.gz" "https://github.com/bluenviron/mediamtx/releases/download/$VERSION/mediamtx_${VERSION}_linux_arm64.tar.gz" || stop "The download failed. Is the Pi online?"
  echo "$SHA256  $TMP/m.tar.gz" | sha256sum -c --quiet || stop "The download is damaged. Run this again."
  tar -xzf "$TMP/m.tar.gz" -C "$TMP"
  sudo install -d /opt/jarvis-eye
  sudo install -m 755 "$TMP/mediamtx" /opt/jarvis-eye/mediamtx

  local flip=
  grep -q 'rpiCameraVFlip: true' /opt/jarvis-eye/mediamtx.yml 2>/dev/null && flip=yes
  # only for devices at home, and the camera is only on while something is watching
  sudo tee /opt/jarvis-eye/mediamtx.yml >/dev/null <<'YML'
rtmp: false
hls: false
srt: false
moq: false
authInternalUsers:
  - user: any
    pass:
    ips: ["127.0.0.1", "::1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fe80::/10", "fc00::/7"]
    permissions:
      - action: read
        path: cam
paths:
  cam:
    source: rpiCamera
    sourceOnDemand: true
    rpiCameraWidth: 640
    rpiCameraHeight: 480
    rpiCameraFPS: 30
    rpiCameraIDRPeriod: 30
    rpiCameraBitrate: 2000000
YML

  [ -z "$flip" ] || sudo sed -i 's/^    source: rpiCamera$/&\n    rpiCameraHFlip: true\n    rpiCameraVFlip: true/' /opt/jarvis-eye/mediamtx.yml

  sudo tee /etc/systemd/system/jarvis-eye.service >/dev/null <<UNIT
[Unit]
Description=JARVIS eye
Wants=network-online.target
After=network-online.target

[Service]
User=$USER
SupplementaryGroups=video render
ExecStart=/opt/jarvis-eye/mediamtx /opt/jarvis-eye/mediamtx.yml
Restart=always
RestartSec=3
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable -q jarvis-eye
  sudo systemctl restart jarvis-eye
  sleep 4
  systemctl is-active -q jarvis-eye || { journalctl -u jarvis-eye -n 20 --no-pager; stop "The streamer didn't start. Send Claude the lines above."; }

  local ip
  ip=$(hostname -I | awk '{print $1}')
  say "Done. Open this on your PC:"
  echo "   http://$ip:8889/cam"
  echo
  echo "See yourself? Then the eye works, and it starts by itself with the Pi."
  echo "Nothing? Run this here and send the last lines: journalctl -u jarvis-eye -n 30 --no-pager"
}
main "$@"
