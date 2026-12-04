import json
import subprocess
from functools import lru_cache
from pathlib import Path

from .config import find_bin


def run(args: list[str], cwd=None):
    cmd = [find_bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *args]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg gagal: {r.stderr.strip()[-1500:]}")


@lru_cache(maxsize=32)
def _probe_cached(path: str, mtime: float) -> dict:
    r = subprocess.run(
        [find_bin("ffprobe"), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(r.stdout)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    fps = 30.0
    if v and v.get("avg_frame_rate", "0/0") != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = float(n) / float(d or 1) or 30.0
    return {
        "duration": float(data["format"]["duration"]),
        "fps": fps,
        "width": int(v["width"]) if v else 0,
        "height": int(v["height"]) if v else 0,
    }


def probe(path: str) -> dict:
    return dict(_probe_cached(path, Path(path).stat().st_mtime))


# Encoder hardware per platform, urut prioritas. Ada di daftar `-encoders` belum tentu jalan
# (mis. build ffmpeg punya nvenc tapi PC tanpa GPU NVIDIA) → dites encode 1 detik dulu.
_HW = {
    "h264_videotoolbox": lambda br: ["-b:v", br, "-allow_sw", "1"],                 # macOS
    "h264_nvenc": lambda br: ["-preset", "p5", "-rc", "vbr", "-b:v", br],         # NVIDIA
    "h264_qsv": lambda br: ["-preset", "medium", "-b:v", br],                      # Intel Quick Sync
    "h264_amf": lambda br: ["-quality", "balanced", "-b:v", br],                   # AMD
}


@lru_cache
def _hw_encoder() -> str | None:
    listed = subprocess.run([find_bin("ffmpeg"), "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    for enc in _HW:
        if enc not in listed:
            continue
        test = subprocess.run([find_bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                               "-i", "testsrc2=s=1080x1920:r=30:d=1", "-c:v", enc, "-f", "null", "-"],
                              capture_output=True, text=True)
        if test.returncode == 0:
            return enc
    return None


def video_encoder_args(intermediate: bool = False) -> list[str]:
    """Encoder hardware kalau ada (VideoToolbox / NVENC / Quick Sync / AMF), fallback libx264.
    intermediate=True: bitrate tinggi untuk file antara (base) supaya encode kedua tidak menurunkan kualitas."""
    enc = _hw_encoder()
    if enc:
        return ["-c:v", enc, *_HW[enc]("24M" if intermediate else "8M")]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14" if intermediate else "20"]
