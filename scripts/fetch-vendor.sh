#!/usr/bin/env bash
# Download binary pihak ketiga yang ikut dibundle di app (standalone, tanpa Homebrew):
#   - ffmpeg + ffprobe static (ada libass untuk subtitle) dari ffmpeg.martin-riedl.de
#   - deno (dipakai yt-dlp untuk challenge JS YouTube) dari rilis resmi denoland
# Hasil: vendor/macos-<arm64|x86_64>/{ffmpeg,ffprobe,deno}
#   ./scripts/fetch-vendor.sh            # arsitektur Mac ini
#   ./scripts/fetch-vendor.sh x86_64     # untuk build Intel
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH=${1:-$(uname -m)}
case "$ARCH" in
  arm64|aarch64) ARCH=arm64;  DENO_T=aarch64-apple-darwin ;;
  x86_64)        ARCH=x86_64; DENO_T=x86_64-apple-darwin ;;
  *) echo "❌ arsitektur tidak dikenal: $ARCH"; exit 1 ;;
esac

OUT=vendor/macos-$ARCH
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$OUT"
echo "▶ vendor untuk $ARCH → $OUT"

curl -fsSL -o "$TMP/deno.zip"    "https://github.com/denoland/deno/releases/latest/download/deno-$DENO_T.zip"
curl -fsSL -o "$TMP/ffmpeg.zip"  "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$ARCH/release/ffmpeg.zip"
curl -fsSL -o "$TMP/ffprobe.zip" "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$ARCH/release/ffprobe.zip"
for z in deno ffmpeg ffprobe; do unzip -o -q "$TMP/$z.zip" -d "$TMP/x"; done

# Verifikasi tanpa menjalankan binary: tanda tangan Developer ID, arsitektur, tidak link ke Homebrew, ada libass
for b in deno ffmpeg ffprobe; do
  f="$TMP/x/$b"
  codesign --verify --strict "$f" || { echo "❌ tanda tangan $b tidak valid"; exit 1; }
  codesign -dv --verbose=2 "$f" 2>&1 | grep -q "^Authority=Developer ID Application" \
    || { echo "❌ $b tidak ditandatangani Developer ID"; exit 1; }
  if otool -L "$f" | tail -n +2 | grep -v -E "^\s*/(System|usr/lib)/" | grep -q .; then
    echo "❌ $b butuh library non-sistem:"; otool -L "$f"; exit 1
  fi
  lipo -archs "$f" | grep -qw "$ARCH" || { echo "❌ $b bukan $ARCH"; exit 1; }
done
strings "$TMP/x/ffmpeg" | grep -- "--enable-libass" >/dev/null || { echo "❌ ffmpeg tanpa libass"; exit 1; }

install -m 755 "$TMP/x/deno" "$TMP/x/ffmpeg" "$TMP/x/ffprobe" "$OUT/"
echo "✓ deno, ffmpeg, ffprobe terverifikasi (Developer ID, $ARCH, standalone, libass)"
