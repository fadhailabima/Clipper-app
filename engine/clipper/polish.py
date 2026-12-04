"""Koreksi ejaan subtitle per klip pakai LLM, tanpa merusak timing kata.

Whisper dengan language="id" menulis istilah Inggris sesuai bunyi ("kos rekod" untuk
"course record"). Di sini kata-kata satu klip dikirim bernomor, model hanya mengembalikan
daftar penggantian {start, end, text}. Timing kata baru dibagi proporsional dari rentang
kata yang diganti, jadi subtitle tetap sinkron.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from openai import OpenAI

from .config import MODEL_FAST

log = logging.getLogger("clipper.polish")

MAX_SPAN = 6        # maks kata yang diganti dalam satu koreksi
MAX_NEW = 8         # maks kata hasil penggantian

SYSTEM = """Kamu korektor subtitle video berbahasa Indonesia hasil speech-to-text.
Perbaiki HANYA kesalahan penulisan:
- Istilah bahasa Inggris yang ditulis sesuai bunyi → ejaan Inggris yang benar
  (mis. "kos rekod" → "course record", "cahin" → "chasing", "mitting" → "meeting").
- Nama orang, merek, tempat, event yang salah eja (pakai konteks judul/channel).
- Kata Indonesia yang jelas salah dengar dan tidak masuk akal di kalimatnya.
JANGAN mengubah slang, gaya bicara, susunan kalimat, atau menambah/menghapus isi.
Jangan memperbaiki tanda baca atau kapitalisasi saja. Kalau ragu, biarkan.
Kembalikan daftar koreksi: start & end = nomor kata (inklusif) yang diganti, text = penggantinya.
Kalau tidak ada yang perlu diperbaiki, kembalikan daftar kosong."""

SCHEMA = {
    "type": "object",
    "properties": {
        "fixes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                    "text": {"type": "string"},
                },
                "required": ["start", "end", "text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["fixes"],
    "additionalProperties": False,
}


def apply_fixes(words: list[dict], fixes: list[dict]) -> list[dict]:
    """Terapkan penggantian ke list kata (tiap kata {word,start,end}). Koreksi tidak valid dibuang."""
    ok, used = [], set()
    for f in sorted(fixes, key=lambda f: f.get("start", -1)):
        s, e = f.get("start"), f.get("end")
        toks = str(f.get("text", "")).split()
        if not isinstance(s, int) or not isinstance(e, int) or not (0 <= s <= e < len(words)):
            continue
        if e - s + 1 > MAX_SPAN or not toks or len(toks) > MAX_NEW:
            continue
        span = set(range(s, e + 1))
        if span & used:
            continue
        if " ".join(toks) == " ".join(w["word"] for w in words[s:e + 1]):
            continue
        used |= span
        ok.append((s, e, toks))

    out, i = [], 0
    for s, e, toks in ok:
        out.extend(words[i:s])
        t0, t1 = words[s]["start"], words[e]["end"]
        total = sum(len(t) for t in toks)
        cur = t0
        punct = words[e].get("p", "")
        for k, t in enumerate(toks):
            last = k == len(toks) - 1
            nxt = t1 if last else cur + (t1 - t0) * len(t) / total
            out.append({"word": t, "start": round(cur, 3), "end": round(nxt, 3), "p": punct if last else ""})
            cur = nxt
        i = e + 1
    out.extend(words[i:])
    return out


def polish_words(words: list[dict], context: dict, api_key: str | None, cache_dir: Path | None = None) -> list[dict]:
    """words = kata-kata satu klip. Return list kata terkoreksi (atau aslinya kalau gagal)."""
    if not words:
        return words
    numbered = " ".join(f"{i}:{w['word']}" for i, w in enumerate(words))
    key = hashlib.sha1((MODEL_FAST + SYSTEM + numbered).encode()).hexdigest()[:16]
    cache = cache_dir / f"polish_{key}.json" if cache_dir else None
    if cache and cache.exists():
        fixes = json.loads(cache.read_text())
    else:
        ctx = "\n".join(f"{k}: {v}" for k, v in context.items() if v)
        try:
            client = OpenAI(api_key=api_key)
            resp = client.responses.create(
                model=MODEL_FAST,
                input=[{"role": "system", "content": SYSTEM},
                       {"role": "user", "content": f"KONTEKS VIDEO:\n{ctx}\n\nKATA BERNOMOR:\n{numbered}"}],
                text={"format": {"type": "json_schema", "name": "fixes", "schema": SCHEMA, "strict": True}},
            )
            fixes = json.loads(resp.output_text)["fixes"]
        except Exception as e:  # koreksi itu bonus — jangan gagalkan render
            log.warning("koreksi subtitle gagal, pakai transkrip asli: %s", e)
            return words
        if cache:
            cache.write_text(json.dumps(fixes, ensure_ascii=False))
    return apply_fixes(words, fixes)
