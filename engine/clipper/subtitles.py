"""Generate subtitle .ASS dari word timestamps. Waktu relatif terhadap awal klip."""
import os
from pathlib import Path

from . import opening

W, H = 1080, 1920

# Warna ASS: &HAABBGGRR
WHITE, BLACK, YELLOW = "&H00FFFFFF", "&H00000000", "&H0000E6FF"
BOX = "&H80000000"

STYLES = {
    # name: (Fontname, size, Primary, Secondary, Outline, Back, Bold, BorderStyle, Outline, Shadow, MarginV, uppercase, max_words)
    "bold_pop":      ("Arial Black", 92, WHITE, WHITE, BLACK, BLACK, 1, 1, 6, 0, 560, True, 3),
    "karaoke":       ("Arial Black", 84, YELLOW, WHITE, BLACK, BLACK, 1, 1, 5, 0, 560, True, 4),
    "clean_minimal": ("Segoe UI" if os.name == "nt" else "Helvetica Neue", 64, WHITE, WHITE, BLACK, "&H96000000", 0, 1, 0, 3, 520, False, 5),
    "boxed":         ("Arial", 70, WHITE, WHITE, BOX, BOX, 1, 3, 14, 0, 540, False, 4),
    # gaya baru — warna "ACC" diganti warna aksen saat build
    "pill":          ("Poppins ExtraBold", 96, WHITE, WHITE, "ACC", "&H64000000", 0, 3, 10, 0, 560, True, 3),
    "punch":         ("Anton", 128, WHITE, WHITE, BLACK, "&H64000000", 0, 1, 7, 3, 560, True, 3),
    "word_pop":      ("Anton", 172, WHITE, WHITE, BLACK, "&H64000000", 0, 1, 8, 4, 600, True, 1),
    "neon":          ("Poppins ExtraBold", 92, WHITE, WHITE, "ACC", "&H00000000", 0, 1, 4, 0, 560, True, 3),
    "editorial":     ("DM Serif Display", 108, WHITE, WHITE, BLACK, "&H8C000000", 0, 1, 0, 4, 540, False, 4),
}
STYLES["emoji_accent"] = STYLES["bold_pop"]  # TODO tahap 2: overlay emoji PNG (libass tidak render color emoji)

# gaya dengan 1 event per kata: tag untuk kata aktif & kata lain ("ACC" = warna aksen).
# pill: kotak (BorderStyle 3) warna aksen di kata aktif, kotak gelap transparan di kata lain.
WORD_TAGS = {
    "bold_pop":  (f"\\c{YELLOW}\\fscx108\\fscy108", ""),
    "emoji_accent": (f"\\c{YELLOW}\\fscx108\\fscy108", ""),
    "pill":      ("\\3a&H00&\\c&H141414&", "\\3c&H000000&\\3a&H70&"),
    "punch":     ("\\cACC\\fscx114\\fscy114", ""),
    "neon":      ("\\cACC\\3c&H101010&\\blur1", "\\blur6"),
    "editorial": ("\\cACC", ""),
}
ITALIC = {"editorial"}


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


# kata sambung yang jangan dibiarkan menggantung di ujung baris (pindah ke baris berikutnya)
_CONNECT = {"dan", "atau", "tapi", "yang", "di", "ke", "dari", "dengan", "untuk", "buat", "sama", "kalau",
            "kalo", "karena", "jadi", "terus", "itu", "ini", "si", "para", "the", "a", "to", "of", "and", "in"}


def _bare(t: str) -> str:
    return "".join(ch for ch in t.lower() if ch.isalnum())


def _chunk(words: list[dict], max_words: int, max_chars: int = 22) -> list[list[dict]]:
    """Pecah kata jadi baris subtitle: utamakan batas kalimat & koma, lalu jeda, lalu panjang.
    Kata sambung di ujung baris dipindah ke baris berikutnya supaya frasa tidak terputus."""
    chunks, cur = [], []
    for w in words:
        if cur:
            prev = cur[-1]
            p = prev.get("p", "")
            gap = w["start"] - prev["end"]
            chars = len(" ".join(x["word"] for x in cur + [w]))
            too_long = len(cur) >= max_words or chars > max_chars
            # kata ini menutup kalimat → jangan sisakan 1 kata sendirian di baris baru:
            #  baris pendek (≤2 kata) boleh sedikit lebih panjang; baris ≥3 kata diseimbangkan (kata
            #  terakhirnya ikut pindah, mis. "ARGENTINA DIBANTU" | "FIFA APA?")
            balance = False
            if too_long and w.get("p") in (".", "?", "!"):
                if len(cur) <= 2 and chars <= max_chars + 4:
                    too_long = False
                elif len(cur) >= 3:
                    balance = True
            # titik dari segmen Whisper sering "palsu" (jeda napas) → baru memecah kalau baris ≥2 kata
            hard = (p in (".", "?", "!") and (len(cur) >= 2 or gap > 0.35)) or gap > 0.5 \
                or (p == "," and len(cur) >= 2)
            if hard or too_long:
                carry = []
                if balance and not hard:
                    carry = [cur.pop()]
                elif too_long and not hard and len(cur) >= 2 and _bare(prev["word"]) in _CONNECT:
                    carry = [cur.pop()]
                chunks.append(cur)
                cur = carry
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(words: list[dict], clip_start: float, clip_end: float, style: str = "bold_pop",
              max_words: int | None = None, hook: tuple[str, float, float] | None = None,
              hook_style: str = "bar", accent: str = opening.ACCENTS["lime"],
              hook_pos: str = "middle") -> str:
    if style not in STYLES:
        style = "bold_pop"
    font, size, prim, sec, outc, back, bold, bstyle, outline, shadow, mv, upper, style_words = STYLES[style]
    acc = opening.ass_color(opening.accent_rgb(accent))
    outc = acc if outc == "ACC" else outc
    italic = -1 if style in ITALIC else 0
    max_words = max_words or style_words
    # baris lebih panjang → batas karakter ikut naik, font sedikit mengecil supaya muat 1080px
    max_chars = 22 if max_words <= style_words else 22 + 6 * (max_words - style_words)
    if max_words > style_words:
        size = int(size * max(0.75, 1 - 0.06 * (max_words - style_words)))

    rel = [
        {"word": _esc(w["word"].upper() if upper else w["word"])
                 + (w.get("p", "") if w.get("p") in ("?", "!") else ""),   # tampilkan ? dan !, titik/koma tidak
         "p": w.get("p", ""),
         "start": w["start"] - clip_start, "end": w["end"] - clip_start}
        for w in words if w["end"] > clip_start and w["start"] < clip_end
    ]

    hook_styles = "\n".join(opening.styles(hook_style, accent)) if hook else ""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{font},{size},{prim},{sec},{outc},{back},{-1 if bold else 0},{italic},0,0,100,100,0,0,{bstyle},{outline},{shadow},2,80,80,{mv},1
{hook_styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    if hook and hook[0].strip():
        lines += opening.events(hook[0], hook[1], hook[2], hook_style, accent,
                                y_center=opening.HOOK_POS.get(hook_pos, opening.HOOK_POS["middle"]))
    chunks = _chunk(rel, max_words, max_chars)
    for ci, ch in enumerate(chunks):
        c_start, c_end = ch[0]["start"], ch[-1]["end"] + 0.15
        if ci + 1 < len(chunks):  # jangan tumpang tindih dengan chunk berikutnya (libass akan menumpuk 2 baris)
            c_end = min(c_end, chunks[ci + 1][0]["start"])
        if style == "word_pop" and max_words == 1:
            # satu kata besar di tengah, muncul dengan efek pop; kata panjang (≥7 huruf) warna aksen
            for i, w in enumerate(ch):
                s = w["start"] if i else c_start
                e = ch[i + 1]["start"] if i + 1 < len(ch) else c_end
                col = f"\\c{acc}" if len(_bare(w["word"])) >= 7 else ""
                lines.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Main,,0,0,0,,"
                             f"{{{col}\\fscx70\\fscy70\\t(0,90,\\fscx112\\fscy112)\\t(90,160,\\fscx100\\fscy100)}}"
                             f"{w['word']}")
        elif style in WORD_TAGS or style == "word_pop":
            # satu event per kata: kata aktif disorot (warna/kotak/skala sesuai gaya)
            on, off = WORD_TAGS.get(style, ("\\cACC\\fscx110\\fscy110", ""))
            on, off = on.replace("ACC", acc), off.replace("ACC", acc)
            for i, w in enumerate(ch):
                s = w["start"] if i else c_start
                e = ch[i + 1]["start"] if i + 1 < len(ch) else c_end
                # tag dipasang SEBELUM spasi pemisah, supaya spasi ikut gaya kata sesudahnya
                # (pill: spasi tidak ikut berkotak)
                text = "".join(f"{{\\r{on if j == i else off}}}{' ' if j else ''}{x['word']}"
                               for j, x in enumerate(ch))
                lines.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Main,,0,0,0,,{text}")
        elif style == "karaoke":
            parts, cursor = [], c_start
            for w in ch:
                gap = int(round((w["start"] - cursor) * 100))
                dur = int(round((w["end"] - w["start"]) * 100))
                if gap > 0:
                    parts.append(f"{{\\k{gap}}}")
                parts.append(f"{{\\kf{max(dur, 1)}}}{w['word']} ")
                cursor = w["end"]
            lines.append(f"Dialogue: 0,{_ts(c_start)},{_ts(c_end)},Main,,0,0,0,,{''.join(parts).strip()}")
        else:
            text = " ".join(w["word"] for w in ch)
            lines.append(f"Dialogue: 0,{_ts(c_start)},{_ts(c_end)},Main,,0,0,0,,{text}")
    return header + "\n".join(lines) + "\n"


def write_ass(path: Path, words, clip_start, clip_end, style="bold_pop", max_words=None, hook=None,
              hook_style="bar", accent=opening.ACCENTS["lime"], hook_pos="middle") -> Path:
    path.write_text(build_ass(words, clip_start, clip_end, style, max_words, hook, hook_style, accent, hook_pos),
                    encoding="utf-8")
    return path
