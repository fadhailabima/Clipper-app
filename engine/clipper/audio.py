"""Musik latar (auto-duck) + SFX sintetis untuk tahap render final.

- SFX dibuat sendiri dengan ffmpeg (lavfi) → tidak ada masalah lisensi:
    whoosh: noise pink yang disaring & di-fade, di transisi cover → video
    pop:    sinus dengan pitch turun cepat, saat teks hook muncul
- Musik diambil dari folder milik user: ~/Movies/Clipper/music (mp3/m4a/wav/aac/flac).
  Musik turun otomatis saat ada suara orang (sidechaincompress dengan suara sebagai pemicu).
"""
from __future__ import annotations

import random
from pathlib import Path

from . import config, ffmpeg

MUSIC_DIR = config.DATA_DIR / "music"
SFX_DIR = config.CACHE_DIR / "sfx"
MUSIC_EXT = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg"}

_SFX = {
    "whoosh": ("anoisesrc=d=0.55:c=pink:a=0.9:r=48000",
               "highpass=f=250,lowpass=f=4500,afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.25,volume=0.55"),
    # swipe: desis pendek yang naik, pas dengan teks yang meluncur masuk (opening title bar/highlight)
    "swipe": ("anoisesrc=d=0.34:c=white:a=0.8:r=48000",
              "highpass=f=1400,lowpass=f=9000,afade=t=in:d=0.2:curve=exp,afade=t=out:st=0.2:d=0.14,volume=0.32"),
    "pop": ("aevalsrc='0.9*sin(2*PI*(380+1500*exp(-t*45))*t)*exp(-t*28)':d=0.18:s=48000",
            "afade=t=out:st=0.12:d=0.06,volume=0.7"),
}


def sfx(name: str) -> Path:
    """Path file SFX (dibuat sekali, lalu di-cache)."""
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    out = SFX_DIR / f"{name}.wav"
    if not out.exists():
        src, af = _SFX[name]
        ffmpeg.run(["-f", "lavfi", "-i", src, "-af", af, "-ac", "2", str(out)])
    return out


def music_tracks() -> list[Path]:
    if not MUSIC_DIR.exists():
        return []
    return sorted(p for p in MUSIC_DIR.rglob("*") if p.suffix.lower() in MUSIC_EXT and not p.name.startswith("."))


def pick_music(seed: str) -> Path | None:
    tracks = music_tracks()
    if not tracks:
        return None
    return random.Random(seed).choice(tracks)


def build(dur: float, *, music: Path | None, music_volume: float, whoosh_at: float | None,
          pop_at: float | None, noise_reduction: bool, first_index: int = 1, pop_kind: str = "pop",
          pad: float = 0.0, fade_start: float | None = None) -> tuple[list[str], str]:
    """Return (input args tambahan, filtergraph audio). Input 0 = video base (suara orang);
    input tambahan mulai di index first_index. Output filtergraph di label [aout]."""
    inputs: list[str] = []
    graph = []
    voice = "[0:a]" + ("highpass=f=80,afftdn=nf=-25," if noise_reduction else "") + "aresample=48000"
    if pad > 0:
        voice += f",apad=pad_dur={pad:.3f}"   # hening untuk frame terakhir yang ditahan
    dur = dur + pad
    mix = ["[v]"]
    idx = first_index

    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        graph.append(voice + ",asplit=2[v][vsc]")
        fade_out = max(0.0, dur - 1.5)
        graph.append(f"[{idx}:a]aresample=48000,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                     f"volume={music_volume:.3f},afade=t=in:d=0.8,afade=t=out:st={fade_out:.3f}:d=1.5[mraw]")
        # musik turun ±12 dB saat ada suara, naik lagi pelan saat jeda
        graph.append("[mraw][vsc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=450:makeup=1[m]")
        mix.append("[m]")
        idx += 1
    else:
        graph.append(voice + "[v]")

    for name, at in (("whoosh", whoosh_at), (pop_kind, pop_at)):
        if at is None:
            continue
        inputs += ["-i", str(sfx(name))]
        ms = max(0, int(at * 1000))
        graph.append(f"[{idx}:a]aresample=48000,adelay={ms}|{ms}[{name}]")
        mix.append(f"[{name}]")
        idx += 1

    # fade awal pendek (anti "klik"); fade akhir mulai setelah kata terakhir selesai.
    # Dipasang SESUDAH loudnorm supaya bagian yang memudar tidak diangkat lagi.
    fs = dur - 0.25 if fade_start is None else min(fade_start, dur - 0.05)
    fs = max(0.0, fs)
    fades = f"afade=t=in:d=0.05,afade=t=out:st={fs:.3f}:d={max(0.05, dur - fs):.3f}"
    if len(mix) > 1:
        graph.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,"
                     f"loudnorm=I=-14:TP=-1.5:LRA=11,{fades}[aout]")
    else:
        graph.append(f"[v]loudnorm=I=-14:TP=-1.5:LRA=11,{fades}[aout]")
    return inputs, ";".join(graph)
