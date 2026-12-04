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


def probe(url: str) -> dict:
    """Ambil metadata video tanpa download."""
    with yt_dlp.YoutubeDL({**_base_opts(), "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "id": info["id"],
        "title": info.get("title"),
        "duration": info.get("duration") or 0,
        "thumbnail": info.get("thumbnail"),
        "channel": info.get("channel") or info.get("uploader"),
    }


def _fmt_eta(s) -> str:
    s = int(s or 0)
    return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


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
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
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
