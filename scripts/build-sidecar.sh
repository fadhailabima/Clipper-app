#!/usr/bin/env bash
# Build engine Python jadi 1 binary + siapkan ffmpeg/ffprobe untuk dibundle Tauri.
# Jalankan di Mac dengan arsitektur target (Apple Silicon / Intel).
#   ./scripts/build-sidecar.sh
#   FFMPEG_DIR=/path/ke/ffmpeg-static ./scripts/build-sidecar.sh   # pakai ffmpeg static
set -euo pipefail
cd "$(dirname "$0")/.."

TRIPLE=$(rustc -vV | sed -n 's/host: //p')
BIN=app/src-tauri/binaries
mkdir -p "$BIN"
echo "▶ target: $TRIPLE"

# 1) engine
cd engine
PY=$(command -v python3.12 || command -v python3.13 || command -v python3.11 || true)
[ -n "$PY" ] || { echo "❌ Butuh Python ≥ 3.11: brew install python@3.12"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt
pyinstaller --noconfirm --clean --onefile --name clipper-engine \
  --collect-submodules uvicorn --collect-all yt_dlp \
  --add-data "assets:assets" \
  main.py
deactivate
cd ..
cp engine/dist/clipper-engine "$BIN/clipper-engine-$TRIPLE"

# 2) ffmpeg + ffprobe + deno
# Urutan: FFMPEG_DIR → vendor/macos-<arch> (standalone, dari ./scripts/fetch-vendor.sh) → ffmpeg-full Homebrew
case "$TRIPLE" in aarch64-*) VARCH=arm64 ;; *) VARCH=x86_64 ;; esac
VENDOR="vendor/macos-$VARCH"
if [ ! -x "$VENDOR/ffmpeg" ] || [ ! -x "$VENDOR/deno" ]; then
  echo "▶ binary standalone belum ada → ./scripts/fetch-vendor.sh $VARCH"
  ./scripts/fetch-vendor.sh "$VARCH"
fi
BREW_FULL="$(brew --prefix 2>/dev/null)/opt/ffmpeg-full/bin"
FFMPEG_DIR=${FFMPEG_DIR:-}
if [ -z "$FFMPEG_DIR" ] && [ -x "$VENDOR/ffmpeg" ]; then FFMPEG_DIR="$VENDOR"; fi
if [ -z "$FFMPEG_DIR" ] && [ -x "$BREW_FULL/ffmpeg" ]; then FFMPEG_DIR="$BREW_FULL"; fi
SRC_DIR=${FFMPEG_DIR:-$(dirname "$(command -v ffmpeg)")}
if ! strings "$SRC_DIR/ffmpeg" | grep -- "--enable-libass" >/dev/null; then
  echo "❌ $SRC_DIR/ffmpeg tidak punya filter 'ass' (libass) → subtitle tidak bisa dirender."
  echo "   brew install ffmpeg-full   atau   FFMPEG_DIR=/path/ffmpeg-static-dengan-libass"
  exit 1
fi
for b in ffmpeg ffprobe; do
  cp "$SRC_DIR/$b" "$BIN/$b-$TRIPLE"
  chmod +x "$BIN/$b-$TRIPLE"
done
cp "$VENDOR/deno" "$BIN/deno-$TRIPLE" && chmod +x "$BIN/deno-$TRIPLE"
if otool -L "$BIN/ffmpeg-$TRIPLE" | grep -q "/opt/homebrew\|/usr/local/Cellar\|/usr/local/opt"; then
  echo "⚠️  ffmpeg dari Homebrew masih link ke library brew → hanya jalan di Mac yang punya brew ffmpeg."
  echo "   Untuk dipindah ke Mac lain, pakai build static: ./scripts/fetch-vendor.sh lalu build ulang"
fi
if otool -L "$BIN/clipper-engine-$TRIPLE" | grep -q "/opt/homebrew"; then
  echo "⚠️  engine masih link ke library Homebrew"
fi

ls -lh "$BIN"
echo "✅ sidecar siap. Lanjut: cd app && npm run tauri build"
