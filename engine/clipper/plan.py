"""Rekomendasi jumlah & durasi klip berdasarkan panjang video.

Heuristik: momen yang benar-benar layak klip itu terbatas. Makin panjang klip, makin jarang
momen yang bisa berdiri sendiri, jadi jarak antar klip (menit video per klip) ikut membesar.
Selain itu total durasi klip dibatasi maksimal ±40% video supaya AI tidak dipaksa
memotong bagian yang biasa saja.
"""
from __future__ import annotations

MAX_COUNT = 30
MIN_SEC, MAX_SEC = 10, 180
COVERAGE = 0.4


def parse_range(duration: str) -> tuple[int, int]:
    """'30-60' → (30, 60). Nilai tidak valid → (30, 60)."""
    try:
        a, b = (int(float(x)) for x in str(duration).split("-", 1))
    except (ValueError, TypeError):
        return 30, 60
    a, b = max(MIN_SEC, min(a, b)), min(MAX_SEC, max(a, b))
    if b - a < 5:
        b = min(MAX_SEC, a + 5)
    return a, b


def spacing_minutes(min_d: int, max_d: int) -> float:
    """Menit video per 1 klip. Klip 15–30s → ±2.5 mnt, 30–60s → ±4.5 mnt, 60–90s → ±7.5 mnt."""
    avg = (min_d + max_d) / 2
    return max(2.5, min(8.0, avg / 10))


def count_for(duration_sec: float, min_d: int, max_d: int) -> int:
    if duration_sec <= 0:
        return 1
    m = duration_sec / 60
    n = round(m / spacing_minutes(min_d, max_d))
    avg = (min_d + max_d) / 2
    n = min(n, int(duration_sec * COVERAGE / avg))
    return max(1, min(MAX_COUNT, n))


def recommended_range(duration_sec: float) -> tuple[int, int]:
    m = duration_sec / 60
    if m < 8:
        return 15, 30   # video pendek: klip pendek & padat
    return 30, 60       # paling umum perform di TikTok/Reels/Shorts


def plan(duration_sec: float, duration: str | None = None) -> dict:
    """duration None → mode rekomendasi; '40-50' → hitung jumlah untuk durasi manual itu."""
    if duration:
        a, b = parse_range(duration)
        mode = "manual"
    else:
        a, b = recommended_range(duration_sec)
        mode = "auto"
    n = count_for(duration_sec, a, b)
    m = duration_sec / 60
    sp = spacing_minutes(a, b)
    note = (f"Video {m:.0f} menit → {n} klip × {a}–{b} detik "
            f"(±1 klip tiap {sp:.1f} menit video).")
    if n == MAX_COUNT:
        note += f" Dibatasi maks {MAX_COUNT} klip."
    elif n * (a + b) / 2 >= duration_sec * COVERAGE * 0.95:
        note += " Dibatasi supaya total klip ≤ 40% durasi video."
    return {"mode": mode, "count": n, "duration": f"{a}-{b}", "min": a, "max": b, "note": note}
