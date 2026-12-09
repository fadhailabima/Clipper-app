"""Transkrip dari caption YouTube (gratis & instan). Whisper hanya fallback.

Caption otomatis (ASR) YouTube format json3 punya timing per kata (tOffsetMs) dan, untuk bahasa
Indonesia/Inggris, sudah bertanda baca. Caption manual hanya punya timing per baris → timing kata
dibagi proporsional panjang kata.

Output sama dengan transcribe(): {"words": [{word, start, end, p}], "segments": [{start, end, text}]}.
"""
from __future__ import annotations

import json
import logging
import re

log = logging.getLogger("clipper.ytcaptions")

_PUNCT = re.compile(r"^(.*?)([.,?!…]+)[\"')\]]*$")
_NOISE = re.compile(r"^\[.*\]$|^\(.*\)$")       # [Musik], [Tepuk tangan]


def _pick(info: dict, language: str) -> tuple[str, str, dict] | None:
    """Pilih track caption: manual dulu, lalu ASR bahasa asli. Return (jenis, kode, format json3)."""
    want = [] if language == "mixed" else [language]
    orig = (info.get("language") or "").split("-")[0]
    if orig and orig not in want:
        want.append(orig)
    if not want:
        want = ["id", "en"]

    def json3(tracks):
        return next((f for f in tracks or [] if f.get("ext") == "json3"), None)

    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    for lang in want:
        for code, tracks in subs.items():          # manual: 'id', 'id-ID', ...
            if code.split("-")[0] == lang and (f := json3(tracks)):
                return "manual", code, f
        # ASR: '<lang>-orig' = bahasa asli video; '<lang>' tanpa -orig bisa terjemahan mesin
        if (f := json3(auto.get(f"{lang}-orig"))):
            return "auto", f"{lang}-orig", f
        if lang == orig and (f := json3(auto.get(lang))):
            return "auto", lang, f
    return None


def _split_punct(tok: str) -> tuple[str, str]:
    m = _PUNCT.match(tok)
    if not m or not m.group(1):
        return tok, ""
    p = m.group(2)
    p = "?" if "?" in p else "!" if "!" in p else "." if ("." in p or "…" in p) else ","
    return m.group(1), p


def parse_json3(data: dict, duration: float | None = None) -> dict:
    words: list[dict] = []
    segments: list[dict] = []
    events = [e for e in data.get("events", []) if e.get("segs")]
    for idx, ev in enumerate(events):
        t0 = ev.get("tStartMs", 0) / 1000
        t1 = t0 + ev.get("dDurationMs", 0) / 1000
        segs = [s for s in ev["segs"] if s.get("utf8", "").strip()]
        if not segs:
            continue
        text = " ".join("".join(s["utf8"] for s in segs).split())
        if _NOISE.match(text):
            continue
        timed = any("tOffsetMs" in s for s in segs)
        toks: list[tuple[str, float]] = []
        if timed:                       # ASR: satu seg = satu kata, offset dari awal event
            for s in segs:
                for k, w in enumerate(s["utf8"].split()):
                    toks.append((w, t0 + s.get("tOffsetMs", 0) / 1000 + k * 0.05))
        else:                           # manual: bagi rentang baris proporsional panjang kata
            ws = text.split()
            total = sum(len(w) + 1 for w in ws) or 1
            cur = t0
            for w in ws:
                toks.append((w, cur))
                cur += (t1 - t0) * (len(w) + 1) / total
        seg_words = []
        for k, (tok, ts) in enumerate(toks):
            if _NOISE.match(tok):
                continue
            w, p = _split_punct(tok)
            seg_words.append({"word": w, "start": round(ts, 3), "end": 0.0, "p": p})
        if not seg_words:
            continue
        words.extend(seg_words)
        segments.append({"start": round(t0, 3), "end": round(t1, 3), "text": text})

    # akhir kata = awal kata berikutnya (maks 1 dtk; jeda panjang = diam)
    words.sort(key=lambda w: w["start"])
    for i, w in enumerate(words):
        nxt = words[i + 1]["start"] if i + 1 < len(words) else w["start"] + 0.6
        w["end"] = round(max(w["start"] + 0.08, min(nxt, w["start"] + 1.0)), 3)
    # baris ASR yang ditampilkan bertumpuk tumpang tindih → rapikan akhir segmen
    for i in range(len(segments) - 1):
        segments[i]["end"] = min(segments[i]["end"], segments[i + 1]["start"]) or segments[i]["end"]
    return {"words": words, "segments": segments,
            "duration": duration or (words[-1]["end"] if words else 0)}


def fetch(info: dict, language: str) -> dict | None:
    """Ambil transkrip dari caption YouTube. None kalau tidak ada / gagal."""
    pick = _pick(info, language)
    if not pick:
        return None
    kind, code, fmt = pick
    import yt_dlp
    from .download import _base_opts
    try:
        with yt_dlp.YoutubeDL(_base_opts()) as ydl:
            data = json.loads(ydl.urlopen(fmt["url"]).read().decode("utf-8"))
    except Exception as e:
        log.warning("ambil caption YouTube gagal: %s", e)
        return None
    tr = parse_json3(data, info.get("duration"))
    if len(tr["words"]) < 20:
        return None
    tr.update({"language": language, "source": f"youtube-{kind}", "track": code})
    return tr
