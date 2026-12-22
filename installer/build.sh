#!/usr/bin/env bash
# Builds dist/JARVIS-Setup-<version>.exe on Linux (needs: nsis). On Windows: makensis -DVERSION=1.0.0 installer\jarvis.nsi
set -euo pipefail
cd "$(dirname "$0")/.."
v="${1:-1.0.0}"
mkdir -p dist
makensis -V2 -DVERSION="$v" installer/jarvis.nsi
(cd dist && sha256sum "JARVIS-Setup-$v.exe" | tee "JARVIS-Setup-$v.exe.sha256")
