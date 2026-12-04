#!/usr/bin/env bash
# Build lengkap: engine (sidecar) + app Tauri + .dmg.
# Pembuatan .dmg kadang gagal "Resource busy" karena macOS (Spotlight/Finder) masih memegang
# disk image sementara → lepas disk itu lalu ulangi langkah dmg saja (maks 3x).
#   ./scripts/build-app.sh            # engine + app
#   SKIP_ENGINE=1 ./scripts/build-app.sh   # kalau hanya UI yang berubah
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"

[ "${SKIP_ENGINE:-}" = "1" ] || ./scripts/build-sidecar.sh

BUNDLE=app/src-tauri/target/release/bundle
cleanup_dmg() {
  for v in /Volumes/dmg.*; do [ -d "$v" ] && hdiutil detach "$v" -force >/dev/null 2>&1 || true; done
  rm -f "$BUNDLE"/macos/rw.*.dmg
}

cd app
if npm run tauri build; then
  :
else
  for i in 1 2 3; do
    echo "⚠️  pembuatan .dmg gagal, lepas disk image sementara lalu ulangi ($i/3)…"
    cleanup_dmg
    sleep 2
    if npm run tauri build -- --bundles dmg; then break; fi
    [ "$i" = 3 ] && { echo "❌ .dmg tetap gagal dibuat"; exit 1; }
  done
fi
cd ..
echo "✅ selesai:"
ls -lh "$BUNDLE"/dmg/*.dmg
