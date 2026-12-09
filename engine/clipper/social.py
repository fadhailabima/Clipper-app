"""Teks cover, teks hook, dan caption TikTok / YouTube Shorts per klip (1 panggilan LLM per klip)."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from openai import OpenAI

from .config import MODEL_FAST

log = logging.getLogger("clipper.social")

SYSTEM = """Kamu social media editor untuk konten short-form (TikTok & YouTube Shorts).
Dari transkrip satu klip, buat:
- cover_text: teks besar di cover, maks 6 kata, bikin penasaran. Tandai SATU kata terpenting
  dengan **dua bintang** (mis. "Modal **300 Ribu** Ikut Ultra").
- hook_text: judul pembuka yang tampil 3 detik pertama, total maks 7 kata, Title Case, dalam DUA
  bagian dipisah " | ": bagian 1 = siapa/apa (konteks, 2–3 kata), bagian 2 = punchline yang bikin
  penasaran (2–4 kata). Contoh: "Lucia Mengungkap | Rahasia Besar", "Gaji Pertama | Langsung Habis?".
  Tiap bagian maks ±18 huruf. Jangan sama persis dengan cover_text.
- tiktok_caption: 1–2 kalimat santai, maks 150 karakter, TANPA hashtag.
- tiktok_hashtags: 3–6 hashtag relevan (tanpa tanda #), campur niche & umum, huruf kecil.
- youtube_title: judul Shorts maks 90 karakter, tanpa hashtag.
- youtube_description: 2–3 kalimat yang menjelaskan isi klip.
- youtube_tags: 5–10 tag (kata kunci pencarian), huruf kecil.
Bahasa mengikuti transkrip. Jangan mengarang fakta yang tidak ada di transkrip.
Jangan clickbait yang menyesatkan."""

SCHEMA = {
    "type": "object",
    "properties": {
        "cover_text": {"type": "string"},
        "hook_text": {"type": "string"},
        "tiktok_caption": {"type": "string"},
        "tiktok_hashtags": {"type": "array", "items": {"type": "string"}},
        "youtube_title": {"type": "string"},
        "youtube_description": {"type": "string"},
        "youtube_tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["cover_text", "hook_text", "tiktok_caption", "tiktok_hashtags",
                 "youtube_title", "youtube_description", "youtube_tags"],
    "additionalProperties": False,
}


def _clean_tag(t: str) -> str:
    return "".join(ch for ch in t.strip().lstrip("#").lower() if ch.isalnum() or ch == "_")


def _hook(t: str) -> str:
    """Rapikan hook 'Bagian 1 | Bagian 2' (maks 2 bagian, maks 10 kata)."""
    parts = [" ".join(p.replace("*", "").split()) for p in t.split("|")]
    parts = [p for p in parts if p]
    if len(parts) > 2:
        parts = [parts[0], " ".join(parts[1:])]
    out, n = [], 0
    for p in parts:
        w = p.split()[: max(0, 10 - n)]
        n += len(w)
        if w:
            out.append(" ".join(w))
    return " | ".join(out)


def normalize(d: dict) -> dict:
    """Rapikan output model (panjang, hashtag) supaya aman dipakai langsung."""
    tags = [t for t in (_clean_tag(x) for x in d.get("tiktok_hashtags", [])) if t][:6]
    yt_tags = [t.strip().lower() for t in d.get("youtube_tags", []) if t.strip()][:10]
    cap = d.get("tiktok_caption", "").strip()[:150]
    return {
        "cover_text": " ".join(d.get("cover_text", "").split()[:8]),
        "hook_text": _hook(d.get("hook_text", "")),
        "tiktok": {
            "caption": cap,
            "hashtags": tags,
            "full": (cap + "\n\n" + " ".join(f"#{t}" for t in tags)).strip(),
        },
        "youtube": {
            "title": d.get("youtube_title", "").strip()[:90],
            "description": d.get("youtube_description", "").strip(),
            "tags": yt_tags,
        },
    }


def fallback(clip: dict) -> dict:
    """Kalau LLM gagal: pakai judul klip hasil pemilihan momen."""
    t = clip.get("title", "")
    return normalize({"cover_text": t, "hook_text": "", "tiktok_caption": t, "tiktok_hashtags": [],
                      "youtube_title": t, "youtube_description": clip.get("reason", ""), "youtube_tags": []})


def generate(clip: dict, text: str, context: dict, api_key: str | None, cache_dir: Path | None = None,
             variant: int = 0, avoid: str | None = None) -> dict:
    """variant > 0: minta alternatif lain (tombol "buat ulang"); avoid = teks hook yang sudah ada."""
    ctx = "\n".join(f"{k}: {v}" for k, v in context.items() if v)
    user = f"KONTEKS VIDEO:\n{ctx}\nJudul klip: {clip.get('title', '')}\n\nTRANSKRIP KLIP:\n{text}"
    if variant:
        user += (f"\n\nBuat ALTERNATIF #{variant} dengan sudut pandang berbeda"
                 + (f"; jangan mirip dengan: \"{avoid}\"" if avoid else "") + ".")
    key = hashlib.sha1((MODEL_FAST + SYSTEM + user).encode()).hexdigest()[:16]
    cache = cache_dir / f"social_{key}.json" if cache_dir else None
    if cache and cache.exists():
        return normalize(json.loads(cache.read_text()))
    try:
        resp = OpenAI(api_key=api_key).responses.create(
            model=MODEL_FAST,
            input=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            text={"format": {"type": "json_schema", "name": "social", "schema": SCHEMA, "strict": True}},
        )
        raw = json.loads(resp.output_text)
    except Exception as e:
        log.warning("generate caption gagal, pakai judul klip: %s", e)
        return fallback(clip)
    if cache:
        cache.write_text(json.dumps(raw, ensure_ascii=False))
    return normalize(raw)


def caption_txt(s: dict) -> str:
    yt = s["youtube"]
    return (f"=== TIKTOK ===\n{s['tiktok']['full']}\n\n"
            f"=== YOUTUBE SHORTS ===\nJudul: {yt['title']}\n\n{yt['description']}\n\n"
            f"Tags: {', '.join(yt['tags'])}\n")
