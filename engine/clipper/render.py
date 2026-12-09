"""Render klip 9:16 dengan ffmpeg: reframe + subtitle + audio (loudnorm, noise reduction)."""
from __future__ import annotations

import logging
from pathlib import Path

from . import ffmpeg
from .config import assets_dir
from .subtitles import write_ass

OUT_W, OUT_H = 1080, 1920

log = logging.getLogger("clipper.render")


def _subs_filter(subs: str | None) -> str:
    if not subs:
        return ""
    from .osutil import fontsdir_opt
    return f",ass={subs}" + fontsdir_opt(assets_dir() / "fonts")


def _video_filter(layout: str, subs: str | None, chain: str | None = None) -> str:
    """chain: filtergraph face tracking (output [fv]) kalau layout auto/split."""
    if chain:
        return chain + f";[fv]null{_subs_filter(subs)},format=yuv420p[vout]"
    fill = f"scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,crop={OUT_W}:{OUT_H}"
    if layout == "blur":
        chain = (f"[0:v]split[a][b];[a]{fill},boxblur=30:5[bg];"
                 f"[b]scale={OUT_W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    elif layout == "16:9":
        chain = f"[0:v]scale={OUT_W}:-2,pad={OUT_W}:{OUT_H}:(ow-iw)/2:(oh-ih)/2:black"
    else:  # crop (atau fallback kalau tracking gagal)
        chain = f"[0:v]{fill}"
    return chain + _subs_filter(subs) + ",format=yuv420p[vout]"


def _tracking_chain(source: str, start: float, end: float, layout: str, out_dir: Path,
                    speech: list[tuple[float, float]] | None = None,
                    active_speaker: bool = True) -> tuple[str | None, dict]:
    """Analisis wajah → tulis track.cmd. Return (filtergraph, info). None kalau tidak perlu/gagal."""
    from . import facetrack
    info = ffmpeg.probe(source)
    w, h = info["width"], info["height"]
    if not w or not h or w / h <= 9 / 16 + 0.01:
        return None, {}  # sumber sudah vertikal
    try:
        tr = facetrack.build_track(source, start, end, w, h, layout, speech=speech,
                                   active_speaker=active_speaker)
    except Exception as e:  # jangan gagalkan render gara-gara tracking
        log.warning("face tracking gagal, fallback center crop: %s", e)
        return None, {"error": str(e)}
    fps = info.get("fps") or 30.0
    facetrack.write_sendcmd(tr, out_dir / "track.cmd", fps=fps)
    meta = {"scenes": len(tr.scenes), "split_scenes": sum(s.mode == "split" for s in tr.scenes),
            "speaker_switches": tr.speaker_switches}
    return facetrack.video_chain(tr, "track.cmd", OUT_W, OUT_H, fps), meta


def _reaction_chain(source: str, start: float, end: float) -> tuple[str | None, dict]:
    """Layout reaction (facecam atas, gameplay bawah). None kalau facecam tidak ketemu."""
    from . import reaction
    info = ffmpeg.probe(source)
    w, h = info["width"], info["height"]
    if not w or not h or w / h < 1.2:
        return None, {"reaction": "sumber bukan landscape"}
    try:
        lay = reaction.detect(source, start, end, w, h, OUT_W, OUT_H)
    except Exception as e:
        log.warning("deteksi facecam gagal: %s", e)
        return None, {"reaction": f"error: {e}"}
    if lay is None:
        return None, {"reaction": "facecam tidak terdeteksi, pakai auto"}
    return reaction.video_chain(lay, OUT_W, OUT_H), {"reaction": lay.info()}


COVER_SEC = 0.5     # durasi cover di awal klip (video diganti gambar cover, audio tetap jalan)

# Penutup klip. after = durasi minimal setelah kata terakhir (kalau jeda aslinya kurang, frame
# terakhir ditahan + hening), vfade = fade gambar ke hitam (detik, 0 = tidak).
ENDINGS = {
    "fade": {"after": 0.55, "vfade": 0.45},   # gambar & suara memudar ke hitam
    "soft": {"after": 0.3, "vfade": 0.0},     # cuma suara memudar (enak untuk loop TikTok)
    "cut":  {"after": 0.0, "vfade": 0.0},     # potong langsung
}


def ending_plan(words: list[dict], start: float, end: float, mode: str) -> dict:
    """Hitung tahan-frame & waktu mulai fade dari jeda asli setelah kata terakhir."""
    cfg = ENDINGS.get(mode, ENDINGS["fade"])
    dur = end - start
    last = max((w["end"] for w in words if w["start"] < end), default=end) - start
    last = min(max(last, 0.0), dur)
    tail = dur - last
    pad = max(0.0, cfg["after"] - tail) if cfg["after"] else 0.0
    total = dur + pad
    if mode == "cut":
        return {"pad": 0.0, "total": dur, "afade": dur - 0.05, "vfade": 0.0}
    return {"pad": round(pad, 3), "total": round(total, 3),
            "afade": round(last + 0.04, 3),                      # suara memudar setelah kata terakhir
            "vfade": min(cfg["vfade"], total - last) if cfg["vfade"] else 0.0}


def render_clip(source: str, out_dir: Path, clip: dict, words: list[dict], *,
                layout: str = "auto", subtitle_style: str | None = "bold_pop",
                noise_reduction: bool = False, sub_words: int = 0,
                cover_text: str | None = None, hook_text: str | None = None,
                music: Path | None = None, music_volume: float = 0.2, sfx: bool = True,
                speech: list[tuple[float, float]] | None = None, active_speaker: bool = True,
                ending: str = "fade", hook_style: str = "bar", accent: str = "lime",
                src_offset: float = 0.0, hook_pos: str = "middle") -> Path:
    """Render 2 tahap:
      1. base.mp4  — reframe (face tracking) + audio mentah, tanpa subtitle (bitrate tinggi)
      2. clip.mp4  — base + subtitle + teks hook + cover di awal + musik/SFX + loudnorm
    speech: rentang waktu (relatif klip) yang berisi suara orang, untuk active speaker.
    src_offset: kalau source hanya potongan video, detik di video asli yang = t0 file potongan.
    clip["start"/"end"] & words tetap memakai waktu video asli."""
    from . import audio, opening
    from .cover import make_cover

    out_dir.mkdir(parents=True, exist_ok=True)
    start, end = clip["start"], clip["end"]
    dur = end - start
    s0, s1 = start - src_offset, end - src_offset     # posisi klip di file source

    # ---- tahap 1: base ----
    chain, track_info = (None, {})
    if layout == "reaction":
        chain, track_info = _reaction_chain(source, s0, s1)
        if chain is None:   # tidak ada facecam → ikuti wajah seperti layout auto
            chain, more = _tracking_chain(source, s0, s1, "auto", out_dir, speech, active_speaker)
            track_info.update(more)
    elif layout in ("auto", "split"):
        chain, track_info = _tracking_chain(source, s0, s1, layout, out_dir, speech, active_speaker)
    clip["track"] = track_info
    ffmpeg.run([
        "-ss", f"{s0:.3f}", "-t", f"{dur:.3f}", "-i", str(Path(source).resolve()),
        "-filter_complex", _video_filter(layout, None, chain),
        "-map", "[vout]", "-map", "0:a:0?",
        *ffmpeg.video_encoder_args(intermediate=True),
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
        "base.mp4",
    ], cwd=out_dir)

    # ---- cover ----
    cover = bool(cover_text and cover_text.strip()) and dur > 3
    if cover:
        clip["cover_frame"] = round(make_cover(out_dir / "base.mp4", out_dir, cover_text, dur,
                                               accent=opening.accent_rgb(accent)), 2)

    # ---- subtitle + hook ----
    hook = None
    if hook_text and hook_text.strip():
        h0 = COVER_SEC if cover else 0.0
        h1 = min(h0 + opening.hook_duration(opening.split_lines(hook_text)), dur - 0.3)
        if h1 - h0 >= 1.0:
            hook = (hook_text, h0, h1)
            clip["hook_style"] = hook_style
    subs = None
    if subtitle_style or hook:
        write_ass(out_dir / "subs.ass", words if subtitle_style else [], start, end,
                  subtitle_style or "bold_pop", max_words=sub_words or None, hook=hook,
                  hook_style=hook_style, accent=accent, hook_pos=hook_pos)
        subs = "subs.ass"  # path relatif (cwd=out_dir) supaya aman dari escaping filtergraph

    # ---- tahap 2: final ----
    end_p = ending_plan(words, start, end, ending)
    total = end_p["total"]
    args = ["-i", "base.mp4"]
    vgraph = "[0:v]" + (f"tpad=stop_mode=clone:stop_duration={end_p['pad']:.3f}" if end_p["pad"] > 0 else "null") \
        + _subs_filter(subs)
    if cover:
        args += ["-loop", "1", "-t", f"{COVER_SEC:.3f}", "-i", "cover.png"]
        vgraph += (f"[sv];[1:v]scale={OUT_W}:{OUT_H},format=yuva420p[cv];"
                   f"[sv][cv]overlay=0:0:eof_action=pass:enable='lt(t,{COVER_SEC:.3f})'")
    if end_p["vfade"] > 0:
        vgraph += f",fade=t=out:st={total - end_p['vfade']:.3f}:d={end_p['vfade']:.3f}"
    vgraph += ",format=yuv420p[vout]"
    clip["ending_mode"] = ending

    a_inputs, agraph = audio.build(
        dur, music=music, music_volume=music_volume, noise_reduction=noise_reduction,
        pad=end_p["pad"], fade_start=end_p["afade"],
        whoosh_at=(COVER_SEC - 0.22) if (sfx and cover) else None,
        pop_at=(hook[1] + 0.02) if (sfx and hook) else None,
        pop_kind="pop" if hook_style == "box" else "swipe",
        first_index=2 if cover else 1)
    clip["music"] = music.name if music else None

    ffmpeg.run([
        *args, *a_inputs,
        "-filter_complex", f"{vgraph};{agraph}",
        "-map", "[vout]", "-map", "[aout]",
        *ffmpeg.video_encoder_args(),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{total:.3f}",
        "-movflags", "+faststart",
        "clip.mp4",
    ], cwd=out_dir)
    (out_dir / "base.mp4").unlink(missing_ok=True)

    # thumbnail untuk UI: cover kalau ada, kalau tidak frame detik ke-1
    src = ["-i", "cover.jpg"] if cover else ["-ss", "1", "-i", "clip.mp4"]
    ffmpeg.run([*src, "-frames:v", "1", "-vf", "scale=360:-2", "-update", "1", "thumb.jpg"], cwd=out_dir)
    return out_dir / "clip.mp4"
