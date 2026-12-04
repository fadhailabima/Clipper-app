"""Pemilihan momen pakai LLM (OpenAI Structured Outputs) + snapping ke batas kata."""
import json
import os

from openai import OpenAI

from .config import MODEL_FAST, MODEL_QUALITY
from .boundaries import refine, snap
from .plan import parse_range

STYLE_GUIDE = {
    "auto": "Pilih momen paling menarik apa pun jenisnya.",
    "funny": "Prioritaskan momen lucu: punchline, reaksi spontan, banter, situasi absurd.",
    "educational": "Prioritaskan insight/tips yang padat dan bisa dipahami tanpa konteks video penuh.",
    "opinion": "Prioritaskan opini tegas, hot take, atau pernyataan kontroversial yang memancing komentar.",
    "emotional": "Prioritaskan cerita personal, momen haru, kerentanan, atau titik balik.",
    "motivation": "Prioritaskan kalimat motivasi, lesson hidup, dan pernyataan yang quotable.",
}


SCHEMA = {
    "type": "object",
    "properties": {
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "title": {"type": "string"},
                    "hook": {"type": "string"},
                    "score": {"type": "integer"},
                    "reason": {"type": "string"},
                },
                "required": ["start", "end", "title", "hook", "score", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["clips"],
    "additionalProperties": False,
}

SYSTEM = """Kamu editor video short-form (TikTok/Reels/Shorts) yang sangat jeli.
Tugasmu memilih potongan dari transkrip berlabel waktu (detik) yang paling berpotensi viral.

Kriteria klip yang bagus:
- 3 detik pertama langsung menarik (hook), tidak diawali basa-basi atau kalimat menggantung.
- Punya payoff/penutup yang jelas: berakhir SETELAH punchline/jawaban/kesimpulan (plus reaksi singkat
  kalau ada), bukan di tengah kalimat, bukan tepat sebelum punchline, bukan saat topik baru dimulai.
- Bisa dipahami berdiri sendiri tanpa menonton video penuh.
- Klip tidak saling tumpang tindih.

Aturan output:
- start dan end dalam detik, ambil dari label waktu transkrip.
- title: judul pendek untuk caption (maks 60 karakter), bahasa sesuai transkrip.
- hook: kalimat pembuka klip.
- score: 0-100 potensi viral.
- reason: alasan singkat."""


def format_transcript(segments: list[dict]) -> str:
    return "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segments)


def _examples_block(examples: list[dict] | None) -> str:
    if not examples:
        return ""
    good = [e for e in examples if e.get("label") == "good"]
    bad = [e for e in examples if e.get("label") == "bad"]
    out = "\n\nContoh dari performa klip sebelumnya:\n"
    for e in good:
        out += f"- PERFORMA BAGUS: \"{e['text'][:300]}\"\n"
    for e in bad:
        out += f"- PERFORMA BURUK: \"{e['text'][:300]}\"\n"
    return out


def _ask(client: OpenAI, model: str, user: str) -> list[dict]:
    resp = client.responses.create(
        model=model,
        input=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        text={"format": {"type": "json_schema", "name": "clips", "schema": SCHEMA, "strict": True}},
    )
    return json.loads(resp.output_text)["clips"]


def _dedupe(clips: list[dict]) -> list[dict]:
    kept = []
    for c in sorted(clips, key=lambda c: -c["score"]):
        if all(c["end"] <= k["start"] or c["start"] >= k["end"] for k in kept):
            kept.append(c)
    return kept


def select_clips(transcript: dict, n: int = 8, duration: str = "30-60", style: str = "auto",
                 keywords: str = "", quality: bool = False, examples: list[dict] | None = None,
                 api_key: str | None = None, refine_bounds: bool = True,
                 cache_dir=None, on_progress=None) -> list[dict]:
    client = OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))
    min_d, max_d = parse_range(duration)

    user = (
        f"Gaya konten: {STYLE_GUIDE.get(style, STYLE_GUIDE['auto'])}\n"
        f"Durasi tiap klip: {min_d}-{max_d} detik.\n"
        f"Jumlah klip: {n * 2 if quality else n} kandidat.\n"
        + (f"Kata kunci fokus (prioritaskan momen yang membahas ini): {keywords}\n" if keywords else "")
        + _examples_block(examples)
        + "\n\nTRANSKRIP:\n" + format_transcript(transcript["segments"])
    )
    clips = _ask(client, MODEL_FAST, user)

    if quality and clips:
        # Rerank: model besar menilai ulang & merapikan batas kandidat
        cand = "\n".join(f"- [{c['start']:.1f}-{c['end']:.1f}] {c['title']} | hook: {c['hook']}" for c in clips)
        rerank = (user + f"\n\nKANDIDAT DARI SCREENING AWAL:\n{cand}\n\n"
                  f"Pilih {n} terbaik (boleh geser start/end agar hook & payoff lebih kuat) dan beri skor ulang.")
        clips = _ask(client, MODEL_QUALITY, rerank)

    words = transcript["words"]
    snapped = [s for c in clips if (s := snap(c, words, min_d, max_d))]
    best = sorted(_dedupe(snapped), key=lambda c: -c["score"])[:n]
    if refine_bounds:
        # rapikan awal & akhir tiap klip dengan konteks ±20 dtk (penutup tuntas, tidak menggantung)
        model = MODEL_QUALITY if quality else MODEL_FAST
        out = []
        for k, c in enumerate(best):
            out.append(refine(c, words, min_d, max_d, api_key, model, cache_dir=cache_dir))
            if on_progress:
                on_progress((k + 1) / len(best))
        best = sorted(_dedupe(out), key=lambda c: -c["score"])
    return best
