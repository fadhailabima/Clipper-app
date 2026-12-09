# Third-party notices

Clipper includes the following third-party programs, which run as separate executables
inside `Clipper.app/Contents/MacOS/`.

## FFmpeg (ffmpeg, ffprobe)
- License: GNU General Public License v3 (built with `--enable-gpl --enable-version3`,
  including libx264, libass, and libfreetype).
- Binary source: https://ffmpeg.martin-riedl.de (static macOS build)
- FFmpeg source code: https://ffmpeg.org/download.html
- GPLv3 license text: https://www.gnu.org/licenses/gpl-3.0.html

FFmpeg is called as a separate process. If you need the exact source code for the version
included in a release, contact the Clipper maintainers. We will supply it, or point you to
the matching build script and source tarball.

## Deno
- License: MIT. Copyright the Deno authors.
- Source: https://github.com/denoland/deno

## Python packages (bundled into `clipper-engine`)
- yt-dlp: Unlicense. https://github.com/yt-dlp/yt-dlp
- yt-dlp-ejs: Unlicense. https://github.com/yt-dlp/ejs
- OpenCV (opencv-python-headless): Apache 2.0. https://github.com/opencv/opencv-python
- NumPy: BSD-3-Clause
- FastAPI, Uvicorn, Pydantic: MIT / BSD
- OpenAI Python SDK: Apache 2.0

## Font
Semua di `engine/assets/fonts` dan `app/public/fonts`, lisensi SIL Open Font License 1.1
(teks lisensi: `engine/assets/fonts/OFL-*.txt`).
- Poppins ExtraBold. Copyright 2020 The Poppins Project Authors. https://github.com/itfoundry/Poppins
- Anton. Copyright 2020 The Anton Project Authors. https://github.com/googlefonts/AntonFont
- DM Serif Display Italic. Copyright 2014-2018 Adobe (Reserved Font Name "Source"), Copyright 2019 Google LLC. https://github.com/googlefonts/dm-fonts

## Model
- YuNet face detection (`face_detection_yunet_2023mar.onnx`): MIT.
  https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet
