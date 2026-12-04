"""Batas awal/akhir klip yang rapi.

Masalah yang diatasi:
- Kata dari Whisper (timestamp per kata) TIDAK punya tanda baca, padahal segmennya punya.
  `punctuate` memindahkan tanda baca segmen ke kata (field "p"), jadi akhir kalimat bisa dideteksi.
- Klip berakhir di tengah kalimat / di kata sambung ("jadi", "terus"), atau titik potongnya
  memakan awal kata berikutnya. `snap` memilih akhir kalimat / jeda alami dan menaruh titik
  potong di tengah jeda antar kata.
- `refine` (LLM, opsional) memilih ulang awal & akhir dengan konteks ±20 dtk supaya penutupnya
  memuat punchline/reaksi dan kalimatnya tuntas.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from bisect import bisect_left
from pathlib import Path

from openai import OpenAI

log = logging.getLogger("clipper.boundaries")

SENT_END = (".", "?", "!")
# kata yang tidak boleh jadi kata terakhir klip (kalimat pasti berlanjut)
DANGLING = {
    "jadi", "terus", "trus", "tapi", "tetapi", "dan", "atau", "karena", "karna", "soalnya", "yang", "kalau",
    "kalo", "nah", "makanya", "sama", "dengan", "di", "ke", "dari", "untuk", "buat", "itu", "ini", "kan",
    "eh", "em", "hmm", "bahwa", "seperti", "kayak", "abis", "habis", "lalu", "sedangkan", "padahal",
    "and", "but", "so", "because", "the", "a", "to", "of", "or", "that", "with",
}
PAUSE = 0.6          # jeda (detik) yang dianggap batas alami walau tanpa tanda baca
TAIL_MAX = 0.8       # ekor setelah kata terakhir (reaksi/napas/tawa), dibatasi jeda ke kata berikutnya
HEAD_MAX = 0.25


def _norm(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def punctuate(words: list[dict], segments: list[dict]) -> list[dict]:
    """Isi w["p"] (tanda baca setelah kata: '.', ',', '?', '!' atau '') dari teks segmen.
    Pencocokan per segmen: urutkan token segmen dengan kata di rentang waktunya."""
    if not words or not segments or any("p" in w for w in words[:50]):
        return words
    for w in words:
        w["p"] = ""
    # tiap kata masuk tepat 1 segmen (berdasar titik tengahnya); segmen bersebelahan sering
    # tumpang tindih sedikit, dan kata pertama segmen berikut jangan ikut dapat tanda baca
    ptr = 0
    for s in sorted(segments, key=lambda s: s["start"]):
        toks = s.get("text", "").split()
        i = ptr
        while i < len(words) and (words[i]["start"] + words[i]["end"]) / 2 < s["start"] - 0.15:
            i += 1
        j = i
        while j < len(words) and (words[j]["start"] + words[j]["end"]) / 2 < s["end"] + 0.02:
            j += 1
        ptr = j
        if not toks:
            continue
        seg_words = words[i:j]
        if not seg_words:
            continue
        # cocokkan token ↔ kata secara berurutan (toleran beda jumlah)
        wi = 0
        for tok in toks:
            core = _norm(tok)
            if not core:
                continue
            for k in range(wi, min(wi + 3, len(seg_words))):
                if _norm(seg_words[k]["word"]) == core or (len(core) > 3 and core[:4] == _norm(seg_words[k]["word"])[:4]):
                    m = re.search(r"[.,?!]+$", tok)
                    if m:
                        seg_words[k]["p"] = m.group(0)[-1]
                    wi = k + 1
                    break
        # akhir segmen hampir selalu akhir kalimat. Waktu kata & segmen Whisper kadang tidak sinkron,
        # jadi pasang hanya ke kata yang teksnya sama dengan token terakhir segmen (cek juga 2 kata sesudahnya)
        last = s["text"].strip()[-1:]
        if last and last.isalnum():
            last = "."   # segmen tanpa tanda baca: ujung segmen Whisper hampir selalu akhir ucapan
        if last and last in SENT_END:
            core = _norm(toks[-1])
            pool = seg_words[-3:] + words[j:j + 2]
            hit = next((w for w in reversed(pool) if _norm(w["word"]) == core), None)
            if hit is not None and not hit["p"]:
                hit["p"] = last
            # kata yang dapat tanda baca dari segmen sebelah tapi teksnya tidak cocok → bersihkan
            if seg_words[-1] is not hit and seg_words[-1]["p"] in SENT_END and _norm(seg_words[-1]["word"]) != core \
                    and hit is not None:
                seg_words[-1]["p"] = ""
    return words


def _is_end(words: list[dict], k: int) -> bool:
    """Apakah kata k bisa jadi kata terakhir klip?"""
    w = words[k]
    if _norm(w["word"]) in DANGLING and w.get("p") not in SENT_END:
        return False
    if w.get("p") in SENT_END:
        return True
    nxt = words[k + 1] if k + 1 < len(words) else None
    return nxt is None or nxt["start"] - w["end"] >= PAUSE


def _is_start(words: list[dict], k: int) -> bool:
    """Apakah kata k bisa jadi kata pertama klip (awal kalimat / setelah jeda)?"""
    if k == 0:
        return True
    prev = words[k - 1]
    return prev.get("p") in SENT_END or words[k]["start"] - prev["end"] >= PAUSE


def cut_points(words: list[dict], i: int, j: int) -> tuple[float, float]:
    """Titik potong di tengah jeda: tidak memotong kata sebelum/sesudah."""
    start = words[i]["start"]
    if i > 0:
        gap = start - words[i - 1]["end"]
        start -= max(0.0, min(HEAD_MAX, gap / 2))
    else:
        start -= HEAD_MAX
    end = words[j]["end"]
    if j + 1 < len(words):
        gap = words[j + 1]["start"] - end
        end += max(0.0, min(TAIL_MAX, gap - 0.08))
    else:
        end += TAIL_MAX
    return round(max(0.0, start), 3), round(end, 3)


def snap(clip: dict, words: list[dict], min_d: float, max_d: float) -> dict | None:
    """Rapikan start/end klip ke awal & akhir kalimat dalam batas durasi."""
    if not words:
        return clip
    starts = [w["start"] for w in words]
    n = len(words)

    # --- awal: kata pertama di sekitar start, mundur ≤3 dtk / maju ≤2 dtk ke awal kalimat
    i0 = max(0, min(bisect_left(starts, clip["start"] - 0.2), n - 1))
    i = i0
    cands = [k for k in range(max(0, i0 - 12), min(n, i0 + 8))
             if _is_start(words, k) and -3.0 <= words[k]["start"] - words[i0]["start"] <= 2.0]
    if cands:
        i = min(cands, key=lambda k: abs(words[k]["start"] - words[i0]["start"]))

    # --- akhir: kata terakhir sebelum end, lalu cari akhir kalimat terdekat (lebih suka maju)
    j0 = i
    while j0 + 1 < n and words[j0 + 1]["end"] <= clip["end"] + 0.2:
        j0 += 1
    t0 = words[i]["start"]
    best, best_cost = None, 1e9
    for k in range(max(i, j0 - 25), min(n, j0 + 30)):
        d = words[k]["end"] - t0
        if d > max_d or not _is_end(words, k):
            continue
        shift = words[k]["end"] - words[j0]["end"]
        if shift > 8 or shift < -10:
            continue
        cost = abs(shift) * (1.0 if shift >= 0 else 1.6)      # memotong lebih awal = kehilangan payoff
        if d < min_d:
            cost += (min_d - d) * 3
        if words[k].get("p") not in SENT_END:
            cost += 1.5                                          # jeda tanpa titik = kurang pasti
        if words[k].get("p") == "?":
            cost += 2.5                                          # berakhir di pertanyaan = jawabannya hilang
        if cost < best_cost:
            best, best_cost = k, cost
    j = best if best is not None else j0
    # tetap tidak boleh berakhir di kata sambung
    while j > i and _norm(words[j]["word"]) in DANGLING and words[j].get("p") not in SENT_END:
        j -= 1
    if words[j]["end"] - words[i]["start"] > max_d:
        while j > i and words[j]["end"] - words[i]["start"] > max_d:
            j -= 1
    if words[j]["end"] - words[i]["start"] < min_d * 0.8:
        return None
    s, e = cut_points(words, i, j)
    return {**clip, "start": s, "end": e}


# ---------------- refine (LLM) ----------------
REFINE_SYSTEM = """Kamu editor video short-form. Kamu diberi satu kandidat klip plus konteks sebelum
dan sesudahnya, dalam bentuk kalimat bernomor. Pilih kalimat AWAL dan AKHIR terbaik.

AWAL: kalimat yang langsung menarik dan bisa dipahami tanpa konteks sebelumnya. Hindari mulai
dengan "jadi", "nah", "terus", jawaban yang pertanyaannya tidak ikut, atau kalimat menggantung.

AKHIR (paling penting): klip harus TUNTAS. Sertakan punchline / jawaban / kesimpulan, dan reaksi
singkat sesudahnya kalau ada (tawa, "anjir", "gila"). Jangan berhenti tepat sebelum punchline.
Jangan berakhir dengan pertanyaan yang jawabannya tidak ikut, atau kalimat yang jelas berlanjut.
Jangan masukkan awal topik baru.

Durasi (waktu akhir kalimat AKHIR − waktu mulai kalimat AWAL) wajib dalam rentang yang diminta."""

REFINE_SCHEMA = {
    "type": "object",
    "properties": {
        "start_id": {"type": "integer"},
        "end_id": {"type": "integer"},
        "ending": {"type": "string"},
    },
    "required": ["start_id", "end_id", "ending"],
    "additionalProperties": False,
}


def sentences(words: list[dict], t0: float, t1: float) -> list[dict]:
    """Pecah kata di [t0, t1] jadi kalimat (berdasar tanda baca / jeda) dengan index kata."""
    out, cur = [], []
    for k, w in enumerate(words):
        if w["end"] < t0 or w["start"] > t1:
            continue
        cur.append(k)
        if _is_end(words, k) and (w.get("p") in SENT_END or len(cur) >= 4):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [{"i": c[0], "j": c[-1], "start": words[c[0]]["start"], "end": words[c[-1]]["end"],
             "text": " ".join(words[k]["word"] + words[k].get("p", "") for k in c)} for c in out]


def refine(clip: dict, words: list[dict], min_d: float, max_d: float, api_key: str | None,
           model: str, cache_dir: Path | None = None, context: float = 20.0) -> dict:
    """Minta LLM memilih kalimat awal & akhir terbaik di sekitar kandidat. Gagal → klip apa adanya."""
    sents = sentences(words, clip["start"] - context, clip["end"] + context)
    if len(sents) < 3:
        return clip
    lines = []
    for n, s in enumerate(sents):
        tag = "  ← kandidat" if abs(s["start"] - clip["start"]) < 1.5 or abs(s["end"] - clip["end"]) < 1.5 else ""
        lines.append(f"{n}. [{s['start']:.1f}-{s['end']:.1f}] {s['text']}{tag}")
    user = (f"Judul klip: {clip.get('title', '')}\nKandidat: {clip['start']:.1f}-{clip['end']:.1f} dtk\n"
            f"Durasi wajib: {min_d}-{max_d} detik.\n\nKALIMAT:\n" + "\n".join(lines))
    key = hashlib.sha1((model + REFINE_SYSTEM + user).encode()).hexdigest()[:16]
    cache = cache_dir / f"refine_{key}.json" if cache_dir else None
    try:
        if cache and cache.exists():
            r = json.loads(cache.read_text())
        else:
            resp = OpenAI(api_key=api_key).responses.create(
                model=model,
                input=[{"role": "system", "content": REFINE_SYSTEM}, {"role": "user", "content": user}],
                text={"format": {"type": "json_schema", "name": "bounds", "schema": REFINE_SCHEMA, "strict": True}},
            )
            r = json.loads(resp.output_text)
            if cache:
                cache.write_text(json.dumps(r, ensure_ascii=False))
    except Exception as e:
        log.warning("refine batas klip gagal, pakai hasil snap: %s", e)
        return clip
    a, b = r.get("start_id"), r.get("end_id")
    if not (isinstance(a, int) and isinstance(b, int) and 0 <= a <= b < len(sents)):
        return clip
    i, j = sents[a]["i"], sents[b]["j"]
    d = words[j]["end"] - words[i]["start"]
    if not (min_d * 0.85 <= d <= max_d * 1.05):
        return clip  # model melanggar durasi → jangan dipakai
    s, e = cut_points(words, i, j)
    return {**clip, "start": s, "end": e, "ending": r.get("ending", "")}
