# Other people's work

Included in this repository:

- **OSIRIS** by simplifaisoul, MIT: webcam list, place names file, cable file, and the code that collects the data for most layers and draws wind and clouds (`jarvis/ui/world/lib/osiris-*`, how it is made: `tools/osiris`). It contains satellite.js, rss-parser, buffer, fflate and @noble/hashes, all MIT (`jarvis/ui/world/LICENSE-osiris.txt`)
- **MapLibre GL JS**, BSD-3-Clause, and **hls.js**, Apache-2.0 (licences in `jarvis/ui/world/lib`)
- **Pixel Agents**, MIT: office art (`jarvis/ui/office/LICENSE-pixel-agents.txt`), with characters based on Metro City by JIK-A-4
- **GeoNames** place data, CC BY 4.0. **TeleGeography** submarine cable data, CC BY-SA
- Map, camera and data sources used while running: `jarvis/ui/world/CREDITS.txt`

Downloaded by the installer from the makers, not included here:

- Python (PSF licence, the build from python-build-standalone by Astral), Rainmeter (GPL-2.0), Microsoft Visual C++ and WebView2
- MediaPlayer plugin by Tudor Butufei (CC BY-SA 4.0) and Chameleon plugin by Socks the Fox
- Kokoro voice (Apache-2.0) through kokoro-onnx, openWakeWord with its "hey jarvis" model (the model is CC BY-NC-SA 4.0, so not for commercial use)
- The Python packages in `requirements.txt`, each with its own licence

JARVIS and Iron Man are Marvel trademarks. This is a non-commercial fan project.

`pi/setup.sh` downloads [MediaMTX](https://github.com/bluenviron/mediamtx) (MIT) onto a Raspberry Pi. It is not included here.

Hand models (`jarvis/hands_model/`): Google MediaPipe, converted by [OpenCV Zoo](https://github.com/opencv/opencv_zoo), Apache License 2.0. The license is next to the files.

Speech recognition on your own PC: [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) by NVIDIA, CC-BY-4.0, converted by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache License 2.0). JARVIS downloads it when he needs it, it isn't in this repository.
