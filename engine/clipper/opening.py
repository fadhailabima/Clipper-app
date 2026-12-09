"""Opening title (teks hook) di detik-detik awal klip, dalam bentuk event ASS.

Gaya:
  bar        — garis aksen vertikal di kiri + judul 2 baris (baris 1 putih, baris 2 warna aksen).
               Garis tumbuh dari tengah, teks meluncur keluar dari balik garis.
  highlight  — baris 1 putih, baris 2 teks gelap di atas blok warna aksen yang tersapu dari kiri.
  box        — kotak gelap di atas layar, huruf kapital, efek pop (gaya lama).
  tape       — tiap baris di atas pita warna aksen yang miring bergantian, menghentak masuk.
  stamp      — cap merah miring, teks putih kapital, efek dicap (membesar → mengecil).
  ticker     — label kecil + band warna aksen selebar layar yang meluncur dari kanan.
  neon       — teks bercahaya (glow warna aksen) dengan efek kedip menyala.
  serif      — serif miring editorial, baris 2 warna aksen, garis tipis tumbuh di bawah.
  sticker    — label putih teks gelap, sedikit miring dengan bayangan, efek pop.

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
    "violet": "A970FF",
}
HOOK_POS = {"middle": 1090, "top": 400}   # tengah: di antara dagu & subtitle; atas: ruang kepala
HOOK_STYLES = ("bar", "highlight", "box", "tape", "stamp", "ticker", "neon", "serif", "sticker")
TITLE_FONT = "Poppins ExtraBold"   # assets/fonts (OFL). Tidak ada → libass pakai font sistem.
CONDENSED = "Anton"                # assets/fonts (OFL), kapital tegas & ramping
SERIF = "DM Serif Display"         # assets/fonts (OFL), italic
STAMP_RED = "E63946"

WHITE = "&H00FFFFFF"
INK = "&H00141414"


def ass_color(rgb: str, alpha: str = "00") -> str:
    rgb = rgb.lstrip("#")
    return f"&H{alpha}{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}".upper()


def tint(rgb: str, k: float) -> str:
    """Campur warna hex dengan putih (k = porsi putih 0..1)."""
    c = [int(rgb[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(v + (255 - v) * k):02X}" for v in c)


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
    red = ass_color(STAMP_RED)
    sh = "&H64000000"
    out += {
        "tape": [f"Style: Tape,{CONDENSED},120,{INK},{INK},{acc},{sh},0,0,0,0,100,100,1,0,3,16,5,5,0,0,0,1"],
        "stamp": [f"Style: Stamp,{CONDENSED},120,{WHITE},{WHITE},{red},{sh},0,0,0,0,100,100,2,0,3,18,0,5,0,0,0,1"],
        "ticker": [f"Style: TickerBig,{CONDENSED},120,{INK},{INK},&H00000000,{sh},0,0,0,0,100,100,1,0,1,0,0,4,0,0,0,1",
                   f"Style: TickerKick,{TITLE_FONT},66,{WHITE},{WHITE},&H00141414,{sh},0,0,0,0,100,100,0,0,3,10,0,4,0,0,0,1",
                   f"Style: TickerBand,Arial,10,{acc},{acc},&H00000000,{sh},0,0,0,0,100,100,0,0,1,0,6,7,0,0,0,1"],
        "neon": [f"Style: NeonGlow,{TITLE_FONT},110,{acc},{acc},{acc},&H00000000,0,0,0,0,100,100,0,0,1,7,0,5,0,0,0,1",
                 f"Style: NeonA,{TITLE_FONT},110,{WHITE},{WHITE},{acc},&H00000000,0,0,0,0,100,100,0,0,1,2,0,5,0,0,0,1"],
        "serif": [f"Style: SerifA,{SERIF},130,{WHITE},{WHITE},&H00000000,&H78000000,0,-1,0,0,100,100,0,0,1,0,4,5,0,0,0,1",
                  f"Style: SerifB,{SERIF},130,{acc},{acc},&H00000000,&H78000000,0,-1,0,0,100,100,0,0,1,0,4,5,0,0,0,1",
                  f"Style: SerifRule,Arial,10,{acc},{acc},&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,0,2,5,0,0,0,1"],
        "sticker": [f"Style: Sticker,{TITLE_FONT},100,{INK},{INK},{WHITE},&H50000000,0,0,0,0,100,100,0,0,3,18,8,5,0,0,0,1"],
    }.get(style, [])
    return out


SUB_TOP = 1225   # tepi atas area subtitle (MarginV ±560) — judul jangan sampai menimpa


def _stack_ys(n: int, lh: int, y_center: int, half: float = 0) -> list[int]:
    """Posisi y tiap baris. half = setengah tinggi visual baris (termasuk padding kotak):
    kalau blok menimpa area subtitle, seluruh blok digeser naik."""
    ys = [round(y_center + (i - (n - 1) / 2) * lh) for i in range(n)]
    over = ys[-1] + half - SUB_TOP
    return [y - round(over) for y in ys] if (half and over > 0 and y_center > H / 2) else ys


def _centered(style: str, lines: list[str], start: float, end: float, accent: str, y_center: int) -> list[str]:
    """Gaya dengan baris di tengah layar (an5): tape, stamp, neon, serif, sticker, ticker."""
    n = len(lines)
    out: list[str] = []
    T = lambda d: _ts(start + d)  # noqa: E731
    e = _ts(end)
    fade = 200
    if style in ("tape", "stamp"):
        up = [l.upper() for l in lines]
        fs = _fit_size(up, 170, W - 230, em=0.31, lo=96)
        lh = round(fs * 1.08)
        for i, (line, y) in enumerate(zip(up, _stack_ys(n, lh, y_center, fs * 0.62))):
            if style == "tape":
                rot = 3 if i % 2 == 0 else -2.5
                d = 0.06 + 0.14 * i
                anim = (f"\\fscx135\\fscy135\\alpha&HFF&\\t(0,90,\\alpha&H00&)"
                        f"\\t(0,170,0.6,\\fscx100\\fscy100)")
                out.append(f"Dialogue: 3,{T(d)},{e},Tape,,0,0,0,,"
                           f"{{\\an5\\pos(540,{y})\\fs{fs}\\frz{rot}{anim}\\fad(0,{fade})}}{line}")
            else:
                d = 0.05
                anim = ("\\fscx175\\fscy175\\alpha&HFF&\\t(0,110,\\alpha&H00&\\fscx92\\fscy92)"
                        "\\t(110,190,\\fscx100\\fscy100)")
                out.append(f"Dialogue: 3,{T(d)},{e},Stamp,,0,0,0,,"
                           f"{{\\an5\\pos(540,{y})\\fs{fs}\\frz-4{anim}\\fad(0,{fade})}}{line}")
        return out

    if style == "ticker":
        kick, big = (lines[0], lines[1]) if n == 2 else ("", lines[0])
        big = big.upper()
        fs = _fit_size([big], 150, W - 140, em=0.34, lo=90)
        bh = round(fs * 1.12)
        y = min(y_center + 30, SUB_TOP - bh)
        # band: drawing selebar layar, meluncur dari kanan
        out.append(f"Dialogue: 2,{T(0.05)},{e},TickerBand,,0,0,0,,"
                   f"{{\\an4\\move({W},{y},0,{y},0,240)\\fad(0,{fade})\\p1}}m 0 0 l {W} 0 l {W} {bh} l 0 {bh}{{\\p0}}")
        out.append(f"Dialogue: 3,{T(0.15)},{e},TickerBig,,0,0,0,,"
                   f"{{\\an4\\fs{fs}\\move({W + 40},{y},70,{y},0,280)\\fad(0,{fade})}}{big}")
        if kick:
            ky = y - bh // 2 - 62
            out.append(f"Dialogue: 3,{T(0.32)},{e},TickerKick,,0,0,0,,"
                       f"{{\\an4\\pos(80,{ky})\\fad(160,{fade})}}{kick.upper()}")
        return out

    if style == "neon":
        fs = _fit_size(lines, 130, W - 200, lo=80)
        lh = round(fs * 0.95)
        flick = "\\alpha&HFF&\\t(0,50,\\alpha&H00&)\\t(60,100,\\alpha&HB0&)\\t(110,160,\\alpha&H00&)"
        for i, (line, y) in enumerate(zip(lines, _stack_ys(n, lh, y_center, fs * 0.6))):
            d = 0.08 + 0.22 * i
            out.append(f"Dialogue: 2,{T(d)},{e},NeonGlow,,0,0,0,,"
                       f"{{\\an5\\pos(540,{y})\\fs{fs}\\blur12{flick}\\fad(0,{fade})}}{line}")
            # inti teks lebih terang dari cahayanya (warna aksen dicampur putih) supaya tetap terbaca
            face = "" if i == 0 and n == 2 else f"\\1c{ass_color(tint(accent, 0.55))}"
            out.append(f"Dialogue: 3,{T(d)},{e},NeonA,,0,0,0,,"
                       f"{{\\an5\\pos(540,{y})\\fs{fs}{face}\\blur1{flick}\\fad(0,{fade})}}{line}")
        return out

    if style == "serif":
        fs = _fit_size(lines, 160, W - 180, em=0.33, lo=96)
        lh = round(fs * 0.82)
        ys = _stack_ys(n, lh, y_center, fs * 0.95)   # + garis di bawah
        for i, (line, y) in enumerate(zip(lines, ys)):
            d = 0.06 + 0.16 * i
            st = "SerifA" if (i == 0 and n == 2) else "SerifB"
            out.append(f"Dialogue: 3,{T(d)},{e},{st},,0,0,0,,"
                       f"{{\\an5\\fs{fs}\\move(540,{y + 26},540,{y},0,320)\\fad(220,{fade})}}{line}")
        ry = ys[-1] + round(fs * 0.55)
        out.append(f"Dialogue: 2,{T(0.35)},{e},SerifRule,,0,0,0,,"
                   f"{{\\an5\\pos(540,{ry})\\fscx0\\t(0,360,0.5,\\fscx100)\\fad(0,{fade})\\p1}}"
                   f"m 0 0 l 360 0 l 360 6 l 0 6{{\\p0}}")
        return out

    # sticker
    fs = _fit_size(lines, 120, W - 260, lo=76)
    lh = round(fs * 1.05)
    for i, (line, y) in enumerate(zip(lines, _stack_ys(n, lh, y_center, fs * 0.62))):
        rot = -3 if i % 2 == 0 else 2
        d = 0.06 + 0.12 * i
        anim = "\\fscx60\\fscy60\\t(0,140,\\fscx108\\fscy108)\\t(140,220,\\fscx100\\fscy100)"
        out.append(f"Dialogue: 3,{T(d)},{e},Sticker,,0,0,0,,"
                   f"{{\\an5\\pos(540,{y})\\fs{fs}\\frz{rot}{anim}\\fad(80,{fade})}}{line}")
    return out


def events(text: str, start: float, end: float, style: str = "bar", accent: str = ACCENTS["lime"],
           y_center: int = 1090) -> list[str]:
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
    if style not in ("bar", "highlight"):
        return _centered(style, lines, start, end, accent, y_center)
    x0 = 92                     # tepi kiri garis aksen
    bar_w, gap = 12, 24
    tx = x0 + bar_w + gap       # tepi kiri teks
    pad_right = 70 if style == "bar" else 90
    fs = _fit_size(lines, 148, W - tx - pad_right)
    lh = round(fs * (0.8 if style == "bar" else 0.98))   # highlight: beri ruang untuk padding blok
    n = len(lines)
    ys = _stack_ys(n, lh, y_center, fs * 0.55)
    fade_out = 220
    out: list[str] = []

    if style == "bar":
        # garis aksen: tumbuh dari tengah (an4 → skala vertikal terhadap titik tengah-kiri).
        # libass meratakan drawing dari bbox 0..max, jadi koordinat dimulai dari 0.
        bh = lh * n + round(fs * 0.08)
        out.append(
            f"Dialogue: 2,{_ts(start)},{_ts(end)},TitleBar,,0,0,0,,"
            f"{{\\an4\\pos({x0},{round(sum(ys) / n)})\\fscy0\\t(0,240,0.6,\\fscy100)\\fad(0,{fade_out})\\p1}}"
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
