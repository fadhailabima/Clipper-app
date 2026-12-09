# TeknaClip — YouTube auto-clipper (macOS)

Tauri 2 + Next.js (UI) · Python FastAPI sidecar (engine) · OpenAI (transkrip + pilih momen) · ffmpeg (render)

```
app/                 Tauri + Next.js
  src/app/page.tsx   UI (opsi seperti mockup)
  src/lib/engine.ts  client API engine + API key (Keychain)
  src-tauri/         Rust: spawn sidecar, simpan key di Keychain
engine/
  main.py            entry: `serve` (API) / `run` (CLI)
  clipper/
    download.py      yt-dlp: info video, download HANYA bagian klip (download_ranges, akurat per frame), audio-only untuk Whisper
    ytcaptions.py    transkrip dari caption YouTube (json3, timing per kata) — gratis & instan
    transcribe.py    fallback: whisper-1 + word timestamps, auto-chunk > 24 MB
    moments.py       LLM pilih momen (Structured Outputs) + snap ke batas kata + rerank (Mode Kualitas)
    subtitles.py     generate .ASS: bold_pop, pill, punch, word_pop, neon, editorial, karaoke, clean_minimal, boxed
    facetrack.py     Auto Focus: YuNet face detection, deteksi cut, kamera halus, split 2 wajah
    reaction.py      layout Stream: deteksi kotak facecam (wajah diam + garis tepi statis) → facecam atas, gameplay bawah
    render.py        9:16 (auto/split/reaction/crop/blur/16:9) + subtitle + loudnorm −14 LUFS + noise reduction
    pipeline.py      orkestrasi job, estimasi biaya, data performa
    plan.py          rekomendasi jumlah & durasi klip dari panjang video
    polish.py        koreksi ejaan subtitle per klip (LLM), timing kata tetap sinkron
    social.py        teks cover & hook + caption TikTok / YouTube Shorts per klip (LLM)
    opening.py       opening title animasi: bar, highlight, tape, stamp, ticker, neon, serif, sticker, box
    cover.py         pilih frame terbaik (wajah besar & tajam) + judul besar → cover.png/jpg
    audio.py         SFX sintetis (whoosh, pop) + musik latar dengan auto-duck (sidechaincompress)
    server.py        FastAPI :8765 (+ render ulang per klip, transkrip sekitar klip, saran hook AI)
scripts/build-sidecar.sh
```

## 1. Prasyarat
```bash
brew install python@3.12 node ffmpeg-full deno
# ffmpeg-full: formula `ffmpeg` biasa tidak ada libass (subtitle) · deno: dipakai yt-dlp untuk YouTube
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
```

## 2. Coba engine via CLI dulu
```bash
cd engine
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY=sk-...
python main.py run "https://youtu.be/XXXX" --count 3 --style funny --subtitle bold_pop
# hasil: ~/Movies/Clipper/jobs/<job-id>/
```

## 3. Dev mode (UI + engine terpisah, hot reload)
```bash
# terminal 1
cd engine && source .venv/bin/activate && python main.py serve --port 8765

# terminal 2
cd app && npm install
CLIPPER_EXTERNAL_ENGINE=1 npm run tauri dev
```
Klik **Set API Key** di pojok kanan atas, nanti key-nya disimpan ke Keychain.

## 4. Build .app / .dmg
```bash
cd app && npm install && cd ..
./scripts/build-app.sh              # engine + app + .dmg (otomatis ulang kalau .dmg 'Resource busy')
# output: app/src-tauri/target/release/bundle/{macos,dmg}/
```
Karena belum di-notarize, kalau macOS blokir:
```bash
xattr -cr /Applications/TeknaClip.app
```

### Apple Silicon + Intel
Sidecar (PyInstaller) harus di-build per arsitektur. Opsi paling gampang:
- Build di Mac M-series → `aarch64-apple-darwin`
- Build di Mac Intel (atau di Mac M-series via Rosetta: `arch -x86_64 zsh`, lalu pakai Python & Homebrew x86_64 di `/usr/local`) → `x86_64-apple-darwin`

Kalau mau 1 universal app: taruh kedua binary di `binaries/`, gabung pakai
`lipo -create -output binaries/clipper-engine-universal-apple-darwin <arm> <x86>` (sama untuk ffmpeg/ffprobe),
lalu `npm run tauri build -- --target universal-apple-darwin`.

**ffmpeg**: binary dari Homebrew link ke library brew, jadi cuma jalan di Mac yang punya brew. Untuk dipindah ke Mac lain, pakai ffmpeg static build:
`FFMPEG_DIR=/path/folder-ffmpeg-static ./scripts/build-sidecar.sh`

## Auto Focus (layout `auto` / `split`)
Per klip: decode 8 fps @640px → deteksi wajah (model `assets/models/face_detection_yunet_2023mar.onnx`) + deteksi
pergantian shot (diperhalus sampai akurat per frame) → per shot dipilih zoom & posisi, kamera "tripod" (diam di dead zone,
pan halus kalau wajah pindah) → file `track.cmd` (sendcmd) mengatur filter crop ffmpeg. Overhead ±5 detik per klip 60 detik.
- `split`: shot dengan 2 wajah berjauhan → panel atas-bawah; shot 1 wajah → Auto Focus biasa.
- Tanpa wajah → crop tengah. Sumber sudah vertikal → tidak di-crop. Parameter tuning ada di atas `facetrack.py`.

## 5. Build Windows (x64)
Installer Windows **harus di-build di Windows** (PyInstaller tidak bisa cross-compile). Dua cara:

**A. Di PC Windows 10/11**
```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS Rustlang.Rustup Microsoft.VisualStudio.2022.BuildTools
# Build Tools: centang "Desktop development with C++", lalu buka terminal baru
rustup default stable-msvc
powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1
# hasil: app\src-tauri\target\release\bundle\nsis\TeknaClip_<versi>_x64-setup.exe
```

**B. Di GitHub Actions (tanpa PC Windows)**: push project ke repo GitHub → tab **Actions** →
**Build Windows** → **Run workflow**. Installer muncul sebagai artifact `TeknaClip-windows` (±20–30 menit).

Catatan Windows:
- ffmpeg: build static BtbN (GPL, termasuk libass); deno: rilis resmi. Diunduh otomatis ke `vendor/windows-x64/`.
- Encoder video: NVENC (NVIDIA) → Quick Sync (Intel) → AMF (AMD) → libx264, dites otomatis.
- Data & hasil klip: `%USERPROFILE%\Videos\Clipper`. API key: Windows Credential Manager.
- Tanpa sertifikat code signing, Windows SmartScreen menampilkan peringatan saat install
  (**More info → Run anyway**). Engine hasil PyInstaller kadang ditandai antivirus (false positive).

## Konfigurasi (env, opsional)
| Env | Default |
|---|---|
| `CLIPPER_MODEL_FAST` | `gpt-5-mini` (screening momen) |
| `CLIPPER_MODEL_QUALITY` | `gpt-5.5` (rerank, Mode Kualitas) |
| `CLIPPER_MODEL_TRANSCRIBE` | `whisper-1` |
| `CLIPPER_DATA_DIR` | `~/Movies/Clipper` |
| `CLIPPER_PRICE_*` | harga untuk estimasi, sesuaikan dengan pricing OpenAI |

Font custom: taruh `.ttf/.otf` di `engine/assets/fonts/`, lalu ganti nama font di `subtitles.py → STYLES`.

## Status fitur
- [x] Link → download → transkrip → AI pilih momen → render 9:16
- [x] Durasi, jumlah klip, gaya konten, bahasa, kata kunci fokus, Mode Kualitas
- [x] Subtitle: Bold Pop, Karaoke, Clean Minimal, Boxed · kata per baris (1–6) · koreksi ejaan AI per klip (istilah Inggris, nama)
- [x] Mode klip: Rekomendasi (jumlah & durasi dari panjang video) atau Manual (durasi preset/custom → jumlah dihitung otomatis), jumlah tetap bebas diubah
- [x] Layout: Crop, Blur, 16:9
- [x] Loudness −14 LUFS, noise reduction
- [x] Estimasi biaya & waktu, cache video + transkrip (re-run tidak bayar transkrip lagi)
- [x] Belajar dari performa (input views per klip → few-shot setelah ≥ 6 data)
- [x] **Tahap 2**: Auto Focus (face tracking OpenCV YuNet, cut per frame, zoom shot lebar), Split 2 wajah
- [x] **Tahap 2 (beta)**: Active speaker — kamera pindah ke wajah yang mulutnya bergerak saat ada suara (diuji di 4 momen 1 video: 3/4 benar)
- [x] Batas klip sadar kalimat: tanda baca segmen → kata, akhir di kalimat tuntas (bukan kata sambung / pertanyaan tanpa jawaban), titik potong di tengah jeda, fade audio · AI merapikan awal & akhir (konteks ±20 dtk)
- [x] Penutup halus: ekor sampai 0,8 dtk (reaksi/tawa ikut), fade gambar ke hitam + suara setelah kata terakhir; frame terakhir ditahan kalau tidak ada jeda (pilihan: Fade hitam / Halus / Potong)
- [x] Subtitle dipecah di batas kalimat & koma, kata sambung tidak menggantung, tampilkan ? dan !
- [x] Cover di frame awal (0,5 dtk, frame terbaik + judul) · teks hook 3 dtk · caption TikTok & YouTube Shorts (`caption.txt` per klip)
- [x] Musik latar dari `~/Movies/Clipper/music` + auto-duck · SFX whoosh/pop (sintetis, bebas lisensi)
- [ ] **Tahap 2**: Jump cut (silencedetect + re-timing subtitle)
- [ ] **Tahap 2**: Emoji Accent (overlay PNG), editor per klip
