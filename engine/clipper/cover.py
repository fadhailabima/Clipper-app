"""Cover di frame awal: pilih frame terbaik dari video base (sudah 9:16, tanpa subtitle),
lalu tempel teks cover besar. Hasil: cover.png (dipakai overlay di awal klip) + cover.jpg (untuk upload).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

from . import ffmpeg
from .config import assets_dir, find_bin
from .opening import ass_color

W, H = 1080, 1920
YELLOW, WHITE = "&H0000E6FF", "&H00FFFFFF"


def best_frame_time(video: Path, dur: float) -> float:
    """Frame dengan wajah besar & tajam di 70% awal klip. Tanpa wajah → frame paling tajam."""
    import cv2
    from .facetrack import _get_detector
    w, h = 270, 480
    end = max(1.0, dur * 0.7)
    cmd = [find_bin("ffmpeg"), "-hide_banner", "-loglevel", "error", "-t", f"{end:.2f}", "-i", str(video),
           "-vf", f"fps=3,scale={w}:{h}", "-an", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    if not n:
        return 0.0
    frames = np.frombuffer(raw[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)
    det = _get_detector(w, h)
    best, best_t = -1.0, 0.0
    for i, f in enumerate(frames):
        t = i / 3
        if t < 0.3:            # hindari frame pertama (sering transisi)
            continue
        gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        _, dets = det.detect(f)
        if dets is not None and len(dets):
            d = max(dets, key=lambda d: d[2] * d[3] * d[-1])
            x, y, fw, fh = (int(max(0, v)) for v in d[:4])
            crop = gray[y:y + fh, x:x + fw]
            sharp = cv2.Laplacian(crop, cv2.CV_64F).var() if crop.size else 0
            # wajah besar, yakin, tajam; sedikit bonus kalau wajah di sepertiga atas (ruang untuk teks)
            score = (fw * fh) * float(d[-1]) * min(sharp, 400) / 400 * (1.15 if y + fh / 2 < h * 0.5 else 1.0)
        else:
            score = cv2.Laplacian(gray, cv2.CV_64F).var() * 0.01
        if score > best:
            best, best_t = score, t
    return best_t


def _ass_text(text: str, color: str = YELLOW) -> str:
    """'Modal **300 Ribu** Ikut' → teks ASS dengan kata bertanda berwarna aksen."""
    text = text.replace("\\", "").replace("{", "(").replace("}", ")").upper()
    return re.sub(r"\*\*(.+?)\*\*", lambda m: f"{{\\c{color}}}{m.group(1)}{{\\c{WHITE}}}", text).replace("*", "")


def _cover_ass(text: str, accent: str | None = None) -> str:
    color = ass_color(accent) if accent else YELLOW
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cover,Arial Black,118,{WHITE},{WHITE},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,9,6,5,90,90,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,Cover,,0,0,0,,{{\\pos(540,1260)}}{_ass_text(text, color)}
"""


def make_cover(base: Path, out_dir: Path, text: str, dur: float, accent: str | None = None) -> float:
    """Tulis cover.png & cover.jpg di out_dir. Return waktu frame yang dipakai."""
    t = best_frame_time(base, dur)
    (out_dir / "cover.ass").write_text(_cover_ass(text, accent), encoding="utf-8")
    from .osutil import fontsdir_opt
    ass = "ass=cover.ass" + fontsdir_opt(assets_dir() / "fonts")
    # gradasi hitam halus dari ±42% tinggi ke bawah (maks ±60% gelap) supaya teks terbaca.
    # Dibuat sebagai lapisan RGBA lalu di-overlay; drawbox transparan di YUV menggeser warna jadi hijau.
    grad = (f"color=c=black:s={W}x{H}:d=1,format=rgba,"
            "geq=r=0:g=0:b=0:a='if(lt(Y\\,H*0.42)\\,0\\,pow((Y-H*0.42)/(H*0.58)\\,1.3)*155)'")
    graph = f"[0:v]format=rgba[f];{grad}[g];[f][g]overlay=0:0,{ass},format=rgb24[out]"
    ffmpeg.run(["-ss", f"{t:.3f}", "-i", base.name, "-filter_complex", graph, "-map", "[out]",
                "-frames:v", "1", "-update", "1", "cover.png"], cwd=out_dir)
    ffmpeg.run(["-i", "cover.png", "-q:v", "2", "-update", "1", "cover.jpg"], cwd=out_dir)
    return t
