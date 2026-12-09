import json
from pathlib import Path

import yt_dlp

from .config import CACHE_DIR, find_bin


def _base_opts() -> dict:
    """YouTube butuh JS runtime (deno) + yt-dlp-ejs untuk challenge. App .app tidak mewarisi PATH
    Homebrew, jadi path deno dicari eksplisit."""
    opts = {"quiet": True, "noplaylist": True}
    try:
        opts["js_runtimes"] = {"deno": {"path": find_bin("deno")}}
    except RuntimeError:
        pass  # tanpa deno: yt-dlp tetap jalan, tapi sebagian format YouTube bisa hilang
    try:
        opts["ffmpeg_location"] = str(Path(find_bin("ffmpeg")).parent)
    except RuntimeError:
        pass
    return opts


FORMAT = "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b"


def extract(url: str) -> dict:
    """Info lengkap yt-dlp (metadata, caption, URL stream terpilih) tanpa download.
    URL stream YouTube kedaluwarsa ±6 jam → panggil ulang untuk job/render ulang baru."""
    with yt_dlp.YoutubeDL({**_base_opts(), "format": FORMAT}) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def meta_of(info: dict) -> dict:
    return {
        "id": info["id"],
        "title": info.get("title"),
        "duration": info.get("duration") or 0,
        "thumbnail": info.get("thumbnail"),
        "channel": info.get("channel") or info.get("uploader"),
    }


def probe(url: str) -> dict:
    """Ambil metadata video tanpa download."""
    with yt_dlp.YoutubeDL({**_base_opts(), "skip_download": True}) as ydl:
        return meta_of(ydl.extract_info(url, download=False))


def video_dir(video_id: str) -> Path:
    d = CACHE_DIR / video_id
    d.mkdir(parents=True, exist_ok=True)
    return d


SECTION_PAD = 2.0   # detik ekstra di kiri-kanan bagian klip (ruang untuk geser awal/akhir sedikit)


def _covering(vdir: Path, start: float, end: float) -> tuple[str, float] | None:
    """Bagian yang sudah pernah didownload & mencakup [start, end] → (path, offset)."""
    for f in vdir.glob("sec_*.mp4"):
        try:
            a, b = (int(x) / 1000 for x in f.stem.split("_")[1:3])
        except ValueError:
            continue
        if a <= max(0.0, start - 0.2) and b >= end + 0.2 and f.stat().st_size > 0:
            return str(f), a
    return None


def section(url: str, info: dict, start: float, end: float, on_progress=None) -> tuple[str, float]:
    """Download HANYA rentang [start, end] (+pad) lewat yt-dlp download_ranges (ffmpeg, stream copy).
    Return (path file, offset): detik t di file = detik offset + t di video asli (akurat per frame).
    Kalau video penuh sudah ada di cache (job lama), pakai itu."""
    vdir = video_dir(info["id"])
    full = vdir / "source.mp4"
    if full.exists() and full.stat().st_size > 0:
        return str(full), 0.0
    if (hit := _covering(vdir, start, end)):
        return hit
    total = info.get("duration") or end + SECTION_PAD
    s = max(0.0, start - SECTION_PAD)
    e = min(total, end + SECTION_PAD)
    stem = f"sec_{int(s * 1000)}_{int(e * 1000)}"
    from yt_dlp.utils import download_range_func

    def hook(d):
        if on_progress and d.get("status") == "downloading":
            done = d.get("downloaded_bytes") or 0
            on_progress(f"{done / 1e6:.1f} MB")

    opts = {
        **_base_opts(),
        "format": FORMAT,
        "merge_output_format": "mp4",
        "outtmpl": str(vdir / f"{stem}.%(ext)s"),
        "download_ranges": download_range_func(None, [(s, e)]),
        "progress_hooks": [hook],
        "concurrent_fragment_downloads": 4,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    out = vdir / f"{stem}.mp4"
    if not out.exists():
        cands = [p for p in vdir.glob(f"{stem}.*") if p.suffix != ".part"]
        if not cands:
            raise RuntimeError("Download bagian klip gagal: file tidak ditemukan")
        cands[0].rename(out)
    return str(out), s


def audio_only(url: str, info: dict) -> Path:
    """Audio saja (±1 MB/menit) untuk Whisper kalau caption YouTube tidak tersedia."""
    vdir = video_dir(info["id"])
    for p in vdir.glob("audio_src.*"):
        if p.suffix != ".part":
            return p
    opts = {**_base_opts(), "format": "ba[ext=m4a]/ba/b", "outtmpl": str(vdir / "audio_src.%(ext)s")}
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    found = [p for p in vdir.glob("audio_src.*") if p.suffix != ".part"]
    if not found:
        raise RuntimeError("Download audio gagal")
    return found[0]


def download(url: str, on_progress=None, on_meta=None) -> dict:
    """Download video (maks 1080p) ke cache. Skip kalau sudah ada."""
    meta = probe(url)
    if on_meta:
        on_meta(dict(meta))
    vdir = CACHE_DIR / meta["id"]
    vdir.mkdir(parents=True, exist_ok=True)
    target = vdir / "source.mp4"
    if target.exists() and target.stat().st_size > 0:
        meta["path"] = str(target)
        return meta

    def hook(d):
        if on_progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                done = d.get("downloaded_bytes", 0)
                msg = f"{done / 1e6:.0f}/{total / 1e6:.0f} MB"
                if d.get("speed"):
                    msg += f" · {d['speed'] / 1e6:.1f} MB/s"
                if d.get("eta") is not None:
                    msg += f" · sisa {_fmt_eta(d['eta'])}"
                on_progress(min(done / total, 1.0), msg)

    opts = {
        **_base_opts(),
        "format": FORMAT,
        "merge_output_format": "mp4",
        "outtmpl": str(vdir / "source.%(ext)s"),
        "progress_hooks": [hook],
        "concurrent_fragment_downloads": 8,   # video HLS/DASH dipecah ratusan fragmen → paralel
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])

    if not target.exists():
        # fallback kalau container hasil merge bukan mp4
        cands = sorted(vdir.glob("source.*"))
        if not cands:
            raise RuntimeError("Download gagal: file tidak ditemukan")
        target = cands[0]

    (vdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    meta["path"] = str(target)
    return meta
