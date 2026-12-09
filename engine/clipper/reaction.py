"""Layout Reaction untuk klip streaming game: facecam di atas, gameplay di bawah.

Sumber khas: gameplay layar penuh 16:9 dengan kotak webcam (facecam) kecil di salah satu sudut.

Alur deteksi facecam:
  1. Sampel klip 2 fps di resolusi kecil, deteksi semua wajah (YuNet, termasuk wajah kecil).
  2. Kelompokkan wajah per posisi. Facecam = kelompok yang hampir selalu ada (≥ 50% sampel) dan
     posisinya nyaris diam. Wajah karakter game ikut bergerak/berganti shot, jadi tersaring.
  3. Tepi kotak webcam dicari dari rata-rata gradien antar sampel: bingkai overlay itu statis,
     sedangkan gradien gameplay yang bergerak memudar saat dirata-rata. Sisi yang tidak ketemu
     diperkirakan dari ukuran wajah.
  4. Panel atas = crop kotak webcam (isi penuh, wajah di tengah). Panel bawah = crop gameplay
     setinggi frame, digeser supaya tidak menimpa facecam.

Tidak ada facecam yang jelas → None (render balik ke layout auto).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("clipper.reaction")

FPS = 2.0                 # sampel per detik (cukup: facecam statis)
MAX_SAMPLES = 120
ANALYZE_W = 640
MIN_FACE = 0.025          # tinggi wajah minimal relatif tinggi frame (facecam sering kecil)
MAX_CAM_FACE = 0.30       # wajah lebih besar dari ini = shot kamera penuh, bukan facecam
PRESENCE = 0.5            # fraksi sampel yang harus punya wajah di posisi facecam
MAX_JITTER = 0.035        # simpangan posisi wajah (fraksi lebar frame) yang masih dianggap diam
TOP_H = 768               # tinggi panel facecam di output 1080x1920 (sisanya gameplay)
SEAM = 6                  # garis hitam pemisah panel


@dataclass
class Layout:
    cam: tuple[int, int, int, int]        # kotak webcam terdeteksi di sumber (x, y, w, h)
    cam_crop: tuple[int, int, int, int]   # crop untuk panel atas (aspect panel)
    game_crop: tuple[int, int, int, int]  # crop untuk panel bawah
    presence: float
    snapped: int                          # berapa sisi kotak yang ketemu dari garis tepi

    def info(self) -> dict:
        return {"cam": list(self.cam), "presence": round(self.presence, 2), "snapped_edges": self.snapped}


def _sample(source: str, start: float, end: float, aw: int, ah: int):
    from .facetrack import _frames
    dur = end - start
    fps = min(FPS, MAX_SAMPLES / max(dur, 1.0))
    return _frames(source, start, dur, aw, ah, fps=fps)


def _clusters(samples: list[list[tuple[float, float, float, float]]], dist: float) -> list[dict]:
    """Kelompokkan wajah (cx, cy, w, h) antar sampel berdasarkan jarak pusat."""
    cl: list[dict] = []
    for i, faces in enumerate(samples):
        for f in faces:
            best = None
            for c in cl:
                d = np.hypot(f[0] - c["cx"], f[1] - c["cy"])
                if d < dist and (best is None or d < best[0]):
                    best = (d, c)
            if best is None:
                cl.append({"cx": f[0], "cy": f[1], "pts": [f], "idx": {i}})
            else:
                c = best[1]
                c["pts"].append(f)
                c["idx"].add(i)
                arr = np.array(c["pts"])
                c["cx"], c["cy"] = float(np.median(arr[:, 0])), float(np.median(arr[:, 1]))
    return cl


def _edge(profile: np.ndarray, lo: int, hi: int, prefer_far: bool) -> int | None:
    """Posisi garis tepi terkuat di profile[lo:hi]. None kalau tidak ada yang menonjol."""
    lo, hi = max(0, lo), min(len(profile), hi)
    if hi - lo < 3:
        return None
    seg = profile[lo:hi]
    peak = int(np.argmax(seg))
    base = float(np.median(seg)) + 1e-6
    if seg[peak] < 2.6 * base or seg[peak] < 6.0:
        return None
    # beberapa puncak setara (bingkai tebal / bayangan) → ambil yang paling luar dari wajah
    strong = np.where(seg >= 0.8 * seg[peak])[0]
    return lo + int(strong.max() if prefer_far else strong.min())


def _fill(box: tuple[float, float, float, float], aspect: float, fx: float, fy: float) -> tuple[float, float, float, float]:
    """Crop terbesar dengan rasio `aspect` di dalam box, sedekat mungkin berpusat di (fx, fy)."""
    x, y, w, h = box
    if w / h > aspect:
        cw, ch = h * aspect, h
    else:
        cw, ch = w, w / aspect
    cx = min(max(fx - cw / 2, x), x + w - cw)
    cy = min(max(fy - ch * 0.42, y), y + h - ch)   # sisakan ruang di atas kepala
    return cx, cy, cw, ch


def _even(v: float) -> int:
    return int(round(v / 2)) * 2


def detect(source: str, start: float, end: float, src_w: int, src_h: int,
           out_w: int = 1080, out_h: int = 1920) -> Layout | None:
    import cv2
    from .facetrack import _get_detector
    aw = min(ANALYZE_W, src_w)
    aw -= aw % 2
    ah = int(round(src_h * aw / src_w / 2)) * 2
    k = src_w / aw
    det = _get_detector(aw, ah)

    samples: list[list[tuple[float, float, float, float]]] = []
    gx = gy = None
    n = 0
    for frame in _sample(source, start, end, aw, ah):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
        ex = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))   # garis vertikal
        ey = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))   # garis horizontal
        gx = ex if gx is None else gx + ex
        gy = ey if gy is None else gy + ey
        n += 1
        _, dets = det.detect(frame)
        fs = []
        if dets is not None:
            for d in dets:
                x, y, w, h, score = d[0], d[1], d[2], d[3], d[-1]
                if score >= 0.6 and h / ah >= MIN_FACE:
                    fs.append((x + w / 2, y + h / 2, w, h))
        samples.append(fs)
    if n < 3:
        return None
    gx, gy = gx / n, gy / n

    # ---- pilih facecam ----
    best = None
    for c in _clusters(samples, dist=0.05 * aw):
        presence = len(c["idx"]) / n
        pts = np.array(c["pts"])
        jitter = float(np.hypot(pts[:, 0].std(), pts[:, 1].std())) / aw
        fh = float(np.median(pts[:, 3]))
        if presence < PRESENCE or jitter > MAX_JITTER or fh / ah > MAX_CAM_FACE:
            continue
        # facecam biasanya di tepi/sudut; wajah di tengah frame lebih mungkin karakter game
        edge_d = min(c["cx"], aw - c["cx"]) / aw
        score = presence * (1 - jitter / MAX_JITTER * 0.5) * (1.25 if edge_d < 0.3 else 1.0)
        if best is None or score > best[0]:
            best = (score, c, presence, pts)
    if best is None:
        return None
    _, c, presence, pts = best
    fx, fy = c["cx"], c["cy"]
    fw, fh = float(np.median(pts[:, 2])), float(np.median(pts[:, 3]))

    # ---- kotak webcam: perkiraan dari wajah, lalu kunci ke garis tepi statis ----
    est_h = fh * 3.4
    est_w = est_h * 16 / 9
    guess = [fx - est_w / 2, fy - est_h * 0.45, fx + est_w / 2, fy + est_h * 0.55]   # x0 y0 x1 y1
    y_lo, y_hi = int(fy - fh * 1.2), int(fy + fh * 1.2)
    x_lo, x_hi = int(fx - fw * 1.2), int(fx + fw * 1.2)
    col = gx[max(0, y_lo):min(ah, y_hi)].mean(axis=0)        # kekuatan garis vertikal per kolom
    row = gy[:, max(0, x_lo):min(aw, x_hi)].mean(axis=1)     # kekuatan garis horizontal per baris
    found = [
        # mulai tepat di luar kotak wajah: facecam sering sempit (tepi bawah tepat di bawah dagu)
        _edge(col, int(fx - fw * 4.5), int(fx - fw * 0.6), prefer_far=True),     # kiri
        _edge(row, int(fy - fh * 3.0), int(fy - fh * 0.65), prefer_far=True),    # atas
        _edge(col, int(fx + fw * 0.6), int(fx + fw * 4.5), prefer_far=False),    # kanan
        _edge(row, int(fy + fh * 0.55), int(fy + fh * 3.5), prefer_far=False),   # bawah
    ]
    lim = [0, 0, aw, ah]
    box = []
    for i, (g, f) in enumerate(zip(guess, found)):
        v = f if f is not None else g
        # kotak menempel tepi frame: perkiraan yang lewat batas → pakai tepi frame
        v = max(v, lim[i]) if i < 2 else min(v, lim[i])
        box.append(float(v))
    x0, y0, x1, y1 = box
    snapped = sum(f is not None for f in found)
    log.debug("facecam fx=%.0f fy=%.0f fw=%.0f fh=%.0f found=%s", fx, fy, fw, fh, found)
    if not (1.6 * fw <= x1 - x0 <= 8 * fw and 1.6 * fh <= y1 - y0 <= 6 * fh):
        x0, y0, x1, y1 = (max(guess[0], 0), max(guess[1], 0), min(guess[2], aw), min(guess[3], ah))
        snapped = 0

    cam = (x0 * k, y0 * k, (x1 - x0) * k, (y1 - y0) * k)
    bot_h = out_h - TOP_H
    cc = _fill(cam, out_w / TOP_H, fx * k, fy * k)

    # ---- gameplay: setinggi frame, rasio panel bawah, hindari kotak webcam ----
    gw = min(src_w, src_h * out_w / bot_h)
    gh = gw * bot_h / out_w
    cands = np.linspace(0, src_w - gw, 25)
    def cost(x: float) -> float:
        ox = max(0.0, min(x + gw, cam[0] + cam[2]) - max(x, cam[0]))
        oy = max(0.0, min((src_h + gh) / 2, cam[1] + cam[3]) - max((src_h - gh) / 2, cam[1]))
        return ox * oy / (cam[2] * cam[3]) * 3 + abs(x + gw / 2 - src_w / 2) / src_w
    gx0 = float(min(cands, key=cost))
    gc = (gx0, (src_h - gh) / 2, gw, gh)

    return Layout(cam=tuple(_even(v) for v in cam), cam_crop=tuple(_even(v) for v in cc),
                  game_crop=tuple(_even(v) for v in gc), presence=presence, snapped=snapped)


def video_chain(lay: Layout, out_w: int = 1080, out_h: int = 1920) -> str:
    """Filtergraph: facecam di atas, gameplay di bawah, garis hitam di sambungan. Output [fv]."""
    cx, cy, cw, ch = lay.cam_crop
    gx, gy, gw, gh = lay.game_crop
    bot = out_h - TOP_H
    return (f"[0:v]split=2[c][g];"
            f"[c]crop={cw}:{ch}:{cx}:{cy},scale={out_w}:{TOP_H}:flags=lanczos,setsar=1[ct];"
            f"[g]crop={gw}:{gh}:{gx}:{gy},scale={out_w}:{bot}:flags=lanczos,setsar=1[gt];"
            f"[ct][gt]vstack,drawbox=x=0:y={TOP_H - SEAM // 2}:w={out_w}:h={SEAM}:color=black:t=fill[fv]")
