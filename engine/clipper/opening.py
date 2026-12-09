"""Opening title (teks hook) di detik-detik awal klip, dalam bentuk event ASS.

Gaya:
  bar        — garis aksen vertikal di kiri + judul 2 baris (baris 1 putih, baris 2 warna aksen).
               Garis tumbuh dari tengah, teks meluncur keluar dari balik garis.
  highlight  — baris 1 putih, baris 2 teks gelap di atas blok warna aksen yang tersapu dari kiri.
  box        — kotak gelap di atas layar, huruf kapital, efek pop (gaya lama).

Waktu event relatif terhadap awal klip. Koordinat di kanvas 1080x1920.
"""
from __future__ import annotations

W, H = 1080, 1920

# warna aksen (RGB hex). ASS memakai &HAABBGGRR.
ACCENTS = {
    "lime": "C6F432",
    "yellow": "FFE14D",
    "cyan": "3DDCFF",
    "pink": "FF5FA2",
    "orange": "FF8A1F",
}
HOOK_STYLES = ("bar", "highlight", "box")
TITLE_FONT = "Poppins ExtraBold"   # assets/fonts (OFL). Tidak ada → libass pakai font sistem.

WHITE = "&H00FFFFFF"
INK = "&H00141414"


def ass_color(rgb: str, alpha: str = "00") -> str:
    rgb = rgb.lstrip("#")
    return f"&H{alpha}{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}".upper()


def accent_rgb(name: str | None) -> str:
    """Nama preset ('lime') atau hex ('#C6F432') → hex 6 digit."""
    h = (name or "").lstrip("#")
    if len(h) == 6 and all(c in "0123456789abcdefABCDEF" for c in h):
        return h.upper()
    return ACCENTS.get(name or "", ACCENTS["lime"])


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").strip()


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def split_lines(text: str) -> list[str]:
    """'Lucia Mengungkap | Rahasia Besar' → 2 baris. Tanpa '|' → dibelah seimbang per karakter."""
    text = text.replace("*", "").strip()
    if "|" in text:
        parts = [" ".join(p.split()) for p in text.split("|")]
        parts = [p for p in parts if p]
        if len(parts) >= 2:
            return [parts[0], " ".join(parts[1:])]
        text = parts[0] if parts else ""
    words = text.split()
    if len(words) < 3 and len(text) <= 16:
        return [text] if text else []
    best, best_diff = 1, 1e9
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        diff = abs(len(a) - len(b)) + (2 if len(a) > len(b) + 4 else 0)   # baris 2 boleh lebih panjang
        if diff < best_diff:
            best, best_diff = i, diff
    return [" ".join(words[:best]), " ".join(words[best:])]


def hook_duration(lines: list[str]) -> float:
    """Lama tampil: cukup untuk dibaca (±0,28 dtk per kata), 2,6–4 detik."""
    n = sum(len(l.split()) for l in lines)
    return max(2.6, min(4.0, 1.5 + 0.3 * n))


# libass menskalakan font supaya ascender+descender = ukuran; untuk Poppins rata-rata lebar huruf
# (campuran kapital/kecil) jadi ±0,37 × ukuran, dan jarak baris enak di ±0,8 × ukuran.
def _fit_size(lines: list[str], base: int, avail: float, em: float = 0.37, lo: int = 84) -> int:
    longest = max((len(l) for l in lines), default=1)
    return int(max(lo, min(base, avail / (em * max(longest, 1)))))


def styles(style: str, accent: str) -> list[str]:
    """Baris 'Style:' tambahan untuk header ASS."""
    acc = ass_color(accent_rgb(accent))
    if style == "box":
        return ["Style: Hook,Arial Black,66,&H00FFFFFF,&H00FFFFFF,&H00000000,&H28000000,"
                "-1,0,0,0,100,100,0,0,3,18,0,8,90,90,250,1"]
    out = [
        # teks putih dengan bayangan lembut
        f"Style: TitleA,{TITLE_FONT},100,{WHITE},{WHITE},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,4,4,0,0,0,1",
        f"Style: TitleB,{TITLE_FONT},100,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,4,4,0,0,0,1",
        f"Style: TitleBar,Arial,10,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,3,7,0,0,0,1",
    ]
    if style == "highlight":
        # blok warna: BorderStyle 3 (kotak opaque), outline = padding kotak
        out.append(f"Style: TitleBox,{TITLE_FONT},100,{INK},{INK},{acc},{acc},0,0,0,0,100,100,0,0,3,16,0,4,0,0,0,1")
    return out


def events(text: str, start: float, end: float, style: str = "bar", accent: str = ACCENTS["lime"],
           y_center: int = 1010) -> list[str]:
    """Event ASS untuk opening title. y_center: posisi tengah blok judul (px)."""
    if style not in HOOK_STYLES:
        style = "bar"
    if style == "box":
        t = _esc(text.replace("|", " ").replace("*", "")).upper()
        t = " ".join(t.split())
        return [f"Dialogue: 1,{_ts(start)},{_ts(end)},Hook,,0,0,0,,"
                f"{{\\fad(0,180)\\fscx70\\fscy70\\t(0,140,\\fscx106\\fscy106)\\t(140,220,\\fscx100\\fscy100)}}{t}"]

    accent = accent_rgb(accent)
    lines = [_esc(l) for l in split_lines(text)][:2]
    if not lines:
        return []
    x0 = 92                     # tepi kiri garis aksen
    bar_w, gap = 12, 24
    tx = x0 + bar_w + gap       # tepi kiri teks
    pad_right = 70 if style == "bar" else 90
    fs = _fit_size(lines, 148, W - tx - pad_right)
    lh = round(fs * (0.8 if style == "bar" else 0.98))   # highlight: beri ruang untuk padding blok
    n = len(lines)
    ys = [round(y_center - lh / 2), round(y_center + lh / 2)] if n == 2 else [y_center]
    fade_out = 220
    out: list[str] = []

    if style == "bar":
        # garis aksen: tumbuh dari tengah (an4 → skala vertikal terhadap titik tengah-kiri).
        # libass meratakan drawing dari bbox 0..max, jadi koordinat dimulai dari 0.
        bh = lh * n + round(fs * 0.08)
        out.append(
            f"Dialogue: 2,{_ts(start)},{_ts(end)},TitleBar,,0,0,0,,"
            f"{{\\an4\\pos({x0},{y_center})\\fscy0\\t(0,240,0.6,\\fscy100)\\fad(0,{fade_out})\\p1}}"
            f"m 0 0 l {bar_w} 0 l {bar_w} {bh} l 0 {bh}{{\\p0}}")
        clip = f"\\clip({x0 + bar_w},0,{W},{H})"   # teks muncul dari balik garis
        for i, (line, y) in enumerate(zip(lines, ys)):
            delay = 0.12 + 0.11 * i
            st = "TitleA" if (i == 0 and n == 2) else "TitleB"
            out.append(
                f"Dialogue: 3,{_ts(start + delay)},{_ts(end)},{st},,0,0,0,,"
                f"{{\\an4\\fs{fs}{clip}\\move({tx - 140},{y},{tx},{y},0,300)"
                f"\\fad(140,{fade_out})}}{line}")
        return out

    # highlight
    for i, (line, y) in enumerate(zip(lines, ys)):
        delay = 0.08 + 0.16 * i
        if i == 0 and n == 2:
            out.append(
                f"Dialogue: 3,{_ts(start + delay)},{_ts(end)},TitleA,,0,0,0,,"
                f"{{\\an4\\fs{fs}\\move({tx},{y + 30},{tx},{y},0,260)\\fad(160,{fade_out})}}{line}")
        else:
            # sapuan blok dari kiri ke kanan lewat \clip yang dianimasikan
            top, bot = y - lh, y + lh
            out.append(
                f"Dialogue: 3,{_ts(start + delay)},{_ts(end)},TitleBox,,0,0,0,,"
                f"{{\\an4\\fs{fs}\\pos({tx},{y})\\clip(0,{top},{tx - 20},{bot})"
                f"\\t(0,280,0.7,\\clip(0,{top},{W},{bot}))\\fad(0,{fade_out})}}{line}")
    return out
