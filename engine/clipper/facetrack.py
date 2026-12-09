"""Auto Focus: deteksi wajah (OpenCV YuNet) → jalur kamera virtual 9:16 yang halus.

Alur:
  1. Decode klip di resolusi kecil (ANALYZE_W) dengan SAMPLE_FPS lewat ffmpeg pipe.
  2. Deteksi wajah per frame + deteksi pergantian scene (beda histogram).
  3. Per scene: tentukan mode ("single" ikuti 1 wajah, atau "split" 2 wajah atas-bawah).
  4. Single: kamera "tripod" — diam selama wajah masih di dead zone, pan halus kalau
     wajah pindah cukup lama. Di pergantian scene kamera langsung lompat (hard cut).
  5. Hasil: keyframe per frame output → file sendcmd untuk filter crop ffmpeg.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import assets_dir, find_bin

SAMPLE_FPS = 8
ANALYZE_W = 640          # resolusi deteksi wajah & cut (cepat)
MOUTH_W = 1920           # resolusi decode untuk crop mulut (active speaker butuh detail bibir)
SCENE_HIST = 0.30         # jarak histogram (Bhattacharyya) ...
SCENE_DIFF = 28.0         # ... atau beda piksel rata-rata (grayscale 64x36) → dianggap ganti shot
MIN_SCENE = 0.6           # detik: scene lebih pendek dari ini digabung (hindari flash/transisi)
DEAD_ZONE = 0.12          # fraksi lebar crop: wajah boleh geser segini tanpa kamera ikut
MOVE_HOLD = 0.5           # detik: wajah harus di luar dead zone selama ini sebelum pan
PAN_SPEED = 0.9           # fraksi lebar crop per detik (maks)
MIN_SCORE = 0.6
MIN_FACE = 0.035          # tinggi wajah minimal relatif tinggi frame (buang wajah kecil di latar)
MAX_ZOOM = 1.5            # zoom maksimal shot lebar (mode single), jaga ketajaman
FACE_TARGET = 0.13        # tinggi wajah ideal relatif tinggi crop (mode single)
HEADROOM = 0.36           # posisi vertikal wajah (fraksi dari atas crop)
SPEAKER_WIN = 13          # sampel (±0.8 dtk kiri-kanan) untuk menghaluskan aktivitas mulut
SPEAKER_HOLD = 6          # sampel (±0.75 dtk) wajah lain harus lebih aktif sebelum pindah speaker
SPEAKER_MARGIN = 1.35     # wajah lain harus ≥ 35% lebih aktif dari speaker sekarang
TRACK_DIST = 0.12         # fraksi lebar sumber: jarak maks untuk dianggap wajah yang sama antar sampel
SPLIT_RATIO = 0.6         # fraksi sampel scene yang harus punya 2 wajah untuk mode split


@dataclass
class Face:
    cx: float   # koordinat sumber (pixel)
    cy: float
    w: float
    h: float
    score: float
    mouth: np.ndarray | None = None   # crop area mulut (grayscale ternormalisasi) untuk active speaker
    tid: int = -1                     # id wajah dalam satu scene (diisi _assign_tracks)


@dataclass
class Scene:
    start: float
    end: float
    mode: str = "single"                      # single | split
    split_xy: list[tuple[float, float]] = field(default_factory=list)  # [(cx,cy) kiri, kanan]
    face_h: float = 0.0                       # median tinggi wajah (untuk ukuran panel split)
    cw: int = 0                               # ukuran & posisi y crop mode single (zoom per scene)
    ch: int = 0
    cy: int = 0
    i0: int = 0                               # rentang index sampel milik scene ini
    i1: int = 0


@dataclass
class Track:
    src_w: int
    src_h: int
    crop_w: int
    crop_h: int
    times: list[float]                        # waktu sampel keyframe (detik, relatif klip)
    xs: list[float]                           # posisi x kiri crop di tiap keyframe
    scenes: list[Scene]
    half_w: int = 0                           # ukuran crop tiap panel split (9:8)
    half_h: int = 0
    speaker_switches: int = 0                 # berapa kali kamera pindah ke pembicara lain

    @property
    def has_split(self) -> bool:
        return any(s.mode == "split" for s in self.scenes)


_detector = None


def _get_detector(w: int, h: int):
    global _detector
    import cv2
    if _detector is None:
        model = assets_dir() / "models" / "face_detection_yunet_2023mar.onnx"
        if not model.exists():
            raise RuntimeError(f"Model face detection tidak ada: {model}")
        _detector = cv2.FaceDetectorYN.create(str(model), "", (w, h), MIN_SCORE, 0.3, 50)
    _detector.setInputSize((w, h))
    return _detector


def _frames(source: str, start: float, dur: float, w: int, h: int, fps: float = SAMPLE_FPS):
    cmd = [find_bin("ffmpeg"), "-hide_banner", "-loglevel", "error",
           "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", source,
           "-vf", f"fps={fps},scale={w}:{h}", "-an",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = w * h * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


def refine_cut(source: str, start: float, t0: float, t1: float) -> float:
    """Cari frame persis pergantian shot di antara dua sampel (decode full fps, 64x36 gray)."""
    w, h = 64, 36
    # filter fps bisa ambil frame ±1/2 interval dari t → cari di jendela lebih lebar
    guess = t1
    t0, t1 = max(0.0, t0 - 1 / SAMPLE_FPS), t1 + 1 / SAMPLE_FPS
    cmd = [find_bin("ffmpeg"), "-hide_banner", "-loglevel", "info",  # info: perlu log showinfo
           "-ss", f"{start + t0:.3f}", "-t", f"{t1 - t0:.3f}", "-copyts", "-i", source,
           "-vf", f"scale={w}:{h},format=gray,showinfo", "-an", "-fps_mode", "passthrough",
           "-f", "rawvideo", "pipe:1"]
    r = subprocess.run(cmd, capture_output=True)
    data = np.frombuffer(r.stdout, np.uint8)
    n = len(data) // (w * h)
    if n < 2:
        return t1
    fr = data[: n * w * h].reshape(n, h * w).astype(np.int16)
    pts = [float(l.split("pts_time:")[1].split()[0]) for l in r.stderr.decode(errors="ignore").splitlines()
           if "pts_time:" in l][:n]
    d = np.abs(np.diff(fr, axis=0)).mean(axis=1)
    i = int(np.argmax(d)) + 1
    if d[i - 1] < SCENE_DIFF * 0.4 or len(pts) != n:
        return guess  # tidak ada lompatan jelas (mis. transisi fade) → pakai perkiraan sampel
    # -copyts → pts absolut di timeline sumber; jadikan relatif ke awal klip
    return pts[i] - start


def analyze(source: str, start: float, end: float, src_w: int, src_h: int) -> tuple[list[float], list[list[Face]], list[int]]:
    """Return (waktu sampel, wajah per sampel, index sampel awal tiap scene)."""
    import cv2
    aw = ANALYZE_W if src_w > ANALYZE_W else src_w
    aw -= aw % 2
    ah = int(round(src_h * aw / src_w / 2)) * 2
    k = src_w / aw
    det = _get_detector(aw, ah)
    # decode sekali di resolusi tinggi; deteksi di versi kecil, mulut di-crop dari versi besar
    hw = min(src_w, MOUTH_W)
    hw -= hw % 2
    hh = int(round(src_h * hw / src_w / 2)) * 2
    km = hw / aw

    times, faces, cuts = [], [], [0]
    prev_hist = prev_small = None
    min_gap = int(MIN_SCENE * SAMPLE_FPS)
    for i, big in enumerate(_frames(source, start, end - start, hw, hh)):
        t = i / SAMPLE_FPS
        frame = cv2.resize(big, (aw, ah), interpolation=cv2.INTER_AREA) if hw != aw else big
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
        if prev_hist is not None:
            hd = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
            pd = float(np.mean(np.abs(small - prev_small)))
            if (hd > SCENE_HIST or pd > SCENE_DIFF) and i - cuts[-1] >= min_gap:
                cuts.append(i)
        prev_hist, prev_small = hist, small

        _, dets = det.detect(frame)
        fs = []
        if dets is not None:
            gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
            for d in dets:
                x, y, w, h, score = d[0], d[1], d[2], d[3], d[-1]
                if score < MIN_SCORE or h / ah < MIN_FACE:
                    continue
                fs.append(Face((x + w / 2) * k, (y + h / 2) * k, w * k, h * k, float(score),
                               mouth=_mouth_crop(gray, d, km)))
        times.append(t)
        faces.append(fs)
    return times, faces, cuts


def _mouth_crop(gray: np.ndarray, d, scale: float = 1.0) -> np.ndarray | None:
    """Crop area mulut dari landmark YuNet (sudut mulut kanan d[10:12], kiri d[12:14]),
    disejajarkan per frame sehingga gerak kepala tidak terhitung sebagai bicara."""
    import cv2
    (x1, y1), (x2, y2) = (d[10] * scale, d[11] * scale), (d[12] * scale, d[13] * scale)
    mw = max(abs(x2 - x1) * 1.7, 6.0)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    x0, x1_ = int(cx - mw / 2), int(cx + mw / 2)
    y0, y1_ = int(cy - mw * 0.25), int(cy + mw * 0.45)   # mulut membuka ke bawah
    h, w = gray.shape
    if x0 < 0 or y0 < 0 or x1_ > w or y1_ > h or x1_ - x0 < 4 or y1_ - y0 < 3:
        return None
    c = cv2.resize(gray[y0:y1_, x0:x1_], (24, 14), interpolation=cv2.INTER_AREA).astype(np.float32)
    return (c - c.mean()) / (c.std() + 4.0)


def _assign_tracks(samp: list[list[Face]], src_w: float) -> int:
    """Beri id ke wajah yang sama antar sampel (cocokkan posisi terdekat). Return jumlah id."""
    last: dict[int, float] = {}
    n = 0
    for fs in samp:
        used = set()
        for f in sorted(fs, key=lambda f: -f.w * f.h):
            cands = [(abs(cx - f.cx), tid) for tid, cx in last.items() if tid not in used]
            cands = [c for c in cands if c[0] < TRACK_DIST * src_w]
            if cands:
                f.tid = min(cands)[1]
            else:
                f.tid, n = n, n + 1
            used.add(f.tid)
            last[f.tid] = f.cx
    return n


def _active_speaker(samp: list[list[Face]], n_tracks: int, talking: list[bool]) -> list[int | None]:
    """Id wajah yang sedang bicara per sampel (None = tidak bisa ditentukan).
    Skor = rata-rata perubahan bentuk mulut (crop resolusi penuh) di jendela ±0.5 dtk, hanya saat
    ada suara. Dicoba: normalisasi per orang & korelasi dengan volume audio → malah lebih buruk
    di video uji, jadi tidak dipakai."""
    n = len(samp)
    act = np.full((n_tracks, n), np.nan)
    prev: dict[int, np.ndarray] = {}
    for i, fs in enumerate(samp):
        seen = set()
        for f in fs:
            if f.mouth is not None and f.tid in prev and talking[i]:
                act[f.tid, i] = float(np.mean(np.abs(f.mouth - prev[f.tid])))
            if f.mouth is not None:
                prev[f.tid] = f.mouth
            seen.add(f.tid)
        for tid in list(prev):
            if tid not in seen:
                prev.pop(tid)   # wajah hilang → jangan bandingkan dengan crop lama
    # hanya wajah yang cukup sering muncul
    presence = np.array([sum(any(f.tid == t for f in fs) for fs in samp) for t in range(n_tracks)])
    keep = [t for t in range(n_tracks) if presence[t] >= max(4, 0.3 * n)]
    if len(keep) < 2:
        return [None] * n
    r = SPEAKER_WIN // 2
    smooth = np.full((n_tracks, n), np.nan)
    for t in keep:
        for i in range(n):
            w = act[t, max(0, i - r): i + r + 1]
            w = w[~np.isnan(w)]
            if len(w) >= 2:
                smooth[t, i] = float(w.mean())
    out: list[int | None] = []
    cur, challenger, streak = None, None, 0
    for i in range(n):
        vals = {t: smooth[t, i] for t in keep if not np.isnan(smooth[t, i])}
        if vals:
            best = max(vals, key=vals.get)
            if cur is None or cur not in vals:
                cur, streak = best, 0
            elif best != cur and vals[best] > vals[cur] * SPEAKER_MARGIN:
                streak = streak + 1 if challenger == best else 1
                challenger = best
                if streak >= SPEAKER_HOLD:
                    cur, streak = best, 0
            else:
                streak = 0
        out.append(cur)
    return out


def _pick_primary(fs: list[Face], prev_x: float | None, crop_w: float) -> Face | None:
    if not fs:
        return None

    def score(f: Face):
        s = f.w * f.h * f.score
        if prev_x is not None and abs(f.cx - prev_x) < crop_w * 0.5:
            s *= 1.6  # stabilitas: lebih suka wajah yang sama dengan sebelumnya
        return s
    return max(fs, key=score)


def _median(xs: list[float], win: int) -> list[float]:
    if len(xs) < 3:
        return xs
    a = np.array(xs)
    r = win // 2
    return [float(np.median(a[max(0, i - r): i + r + 1])) for i in range(len(a))]


def _follow(targets: list[float], dt: float, crop_w: float, snaps: set[int] | None = None) -> list[float]:
    """Kamera tripod: diam di dead zone, pan dengan easing kalau target pindah cukup lama.
    snaps: index sampel tempat kamera langsung lompat (pindah pembicara = cut, bukan pan)."""
    cam = targets[0]
    out, outside, goal = [], 0.0, None
    dz = DEAD_ZONE * crop_w
    vmax = PAN_SPEED * crop_w * dt
    for i, t in enumerate(targets):
        if snaps and i in snaps:
            cam, goal, outside = t, None, 0.0
        if goal is None:
            if abs(t - cam) > dz:
                outside += dt
                if outside >= MOVE_HOLD:
                    goal = t
            else:
                outside = 0.0
        if goal is not None:
            goal = goal * 0.7 + t * 0.3       # goal ikut update pelan selama pan
            step = (goal - cam) * 0.35         # ease-out
            step = max(-vmax, min(vmax, step))
            cam += step
            if abs(goal - cam) < crop_w * 0.01:
                cam, goal, outside = goal, None, 0.0
        out.append(cam)
    return out


def _split_positions(samples: list[list[Face]], crop_w: float) -> tuple[float, list[tuple[float, float]], float]:
    """Fraksi sampel yang punya 2 wajah terpisah jauh, posisi median (kiri, kanan), tinggi wajah."""
    lefts, rights, hs, n = [], [], [], 0
    for fs in samples:
        if len(fs) < 2:
            continue
        two = sorted(sorted(fs, key=lambda f: f.w * f.h, reverse=True)[:2], key=lambda f: f.cx)
        # dua wajah harus beda ukuran wajar & cukup jauh (tidak muat di satu crop 9:16)
        a, b = two
        if b.cx - a.cx < crop_w * 0.7 or min(a.h, b.h) / max(a.h, b.h) < 0.45:
            continue
        n += 1
        lefts.append((a.cx, a.cy))
        rights.append((b.cx, b.cy))
        hs += [a.h, b.h]
    if not n:
        return 0.0, [], 0.0
    med = lambda pts: (float(np.median([p[0] for p in pts])), float(np.median([p[1] for p in pts])))
    return n / max(1, len(samples)), [med(lefts), med(rights)], float(np.median(hs))


def build_track(source: str, start: float, end: float, src_w: int, src_h: int, layout: str,
                speech: list[tuple[float, float]] | None = None, active_speaker: bool = True) -> Track:
    """speech: rentang waktu (relatif klip) yang ada suara orang. None = anggap selalu ada suara."""
    crop_h = src_h - src_h % 2
    crop_w = min(src_w, int(round(crop_h * 9 / 16 / 2)) * 2)
    times, faces, cuts = analyze(source, start, end, src_w, src_h)
    dur = end - start
    if not times:
        times, faces, cuts = [0.0], [[]], [0]

    bounds = cuts + [len(times)]
    scenes, xs = [], []
    talking_all = [True] * len(times) if speech is None else \
        [any(a - 0.15 <= t <= b + 0.15 for a, b in speech) for t in times]
    switches = 0
    dt = 1 / SAMPLE_FPS
    for si in range(len(cuts)):
        a, b = bounds[si], bounds[si + 1]
        samp = faces[a:b]
        sc = Scene(start=times[a], end=dur, i0=a, i1=b)
        if si > 0:
            sc.start = refine_cut(source, start, times[a - 1], times[a])
            scenes[-1].end = sc.start

        if layout == "split":
            frac, pos, fh = _split_positions(samp, crop_w)
            if frac >= SPLIT_RATIO:
                sc.mode, sc.split_xy, sc.face_h = "split", pos, fh

        # active speaker: kalau ada ≥2 wajah, ikuti yang mulutnya bergerak saat ada suara
        n_tracks = _assign_tracks(samp, src_w)
        speaker = _active_speaker(samp, n_tracks, talking_all[a:b]) \
            if (active_speaker and n_tracks >= 2) else [None] * len(samp)

        # jalur single (tetap dihitung untuk scene split sebagai fallback)
        raw, prev, prim, snaps, last_spk = [], None, [], set(), None
        for i, fs in enumerate(samp):
            f = next((x for x in fs if speaker[i] is not None and x.tid == speaker[i]), None) \
                or _pick_primary(fs, prev, crop_w)
            if f is not None:
                if speaker[i] is not None and last_spk is not None and speaker[i] != last_spk \
                        and prev is not None and abs(f.cx - prev) > crop_w * 0.5:
                    snaps.add(i)
                    switches += 1
                if speaker[i] is not None:
                    last_spk = speaker[i]
                prev = f.cx
                prim.append(f)
            raw.append(prev)
        sc.ch, sc.cw, sc.cy = crop_h, crop_w, (src_h - crop_h) // 2
        if prim:
            fh = float(np.median([f.h for f in prim]))
            fy = float(np.median([f.cy for f in prim]))
            ch = int(min(crop_h, max(crop_h / MAX_ZOOM, fh / FACE_TARGET)))
            ch -= ch % 2
            sc.ch, sc.cw = ch, min(src_w, int(round(ch * 9 / 16 / 2)) * 2)
            sc.cy = int(min(max(fy - ch * HEADROOM, 0), src_h - ch)) & ~1
        valid = [x for x in raw if x is not None]
        if not valid:
            targets = [src_w / 2] * len(samp)
        else:
            first = valid[0]
            filled, last = [], first
            for x in raw:
                last = x if x is not None else last
                filled.append(last)
            targets = _median(filled, 5)
            for i in sorted(snaps):          # median menunda lompatan 2 sampel → lompat langsung ke target baru
                for j in range(i, min(i + 3, len(targets))):
                    targets[j] = filled[j]
        cam = _follow(targets, dt, sc.cw, snaps)
        xs.extend(min(max(c - sc.cw / 2, 0), src_w - sc.cw) for c in cam)
        scenes.append(sc)

    half_w, half_h = _panel_size(scenes, src_w, src_h)
    return Track(src_w, src_h, crop_w, crop_h, times, xs, scenes, half_w, half_h, switches)


def _panel_size(scenes: list[Scene], src_w: int, src_h: int) -> tuple[int, int]:
    """Ukuran crop panel split (rasio 9:8): wajah ±1/4 tinggi panel, maks upscale ±2.5x."""
    fh = [s.face_h for s in scenes if s.mode == "split" and s.face_h]
    max_w = min(src_w // 2, int(src_h * 9 / 8))
    w = max_w
    if fh:
        w = int(float(np.median(fh)) * 4.0 * 9 / 8)
    w = max(min(w, max_w), min(max_w, 432))   # 1080/432 = 2.5x
    w -= w % 2
    return w, int(round(w * 8 / 9 / 2)) * 2


def _half_xy(tr: Track, cx: float, cy: float) -> tuple[int, int]:
    x = min(max(cx - tr.half_w / 2, 0), tr.src_w - tr.half_w)
    # wajah sedikit di atas tengah panel (headroom)
    y = min(max(cy - tr.half_h * 0.42, 0), tr.src_h - tr.half_h)
    return int(x), int(y)


def write_sendcmd(tr: Track, path: Path, fps: float = 30.0) -> None:
    """Keyframe → perintah sendcmd per frame output (interpolasi linear dalam scene, cut = lompat)."""
    lines = []
    times, xs = tr.times, tr.xs
    dur = tr.scenes[-1].end
    last, k = None, -1
    eps = 0.3 / fps
    for i in range(max(1, int(dur * fps) + 1)):
        t = i / fps
        new_scene = False
        while k + 1 < len(tr.scenes) and tr.scenes[k + 1].start <= t + 1e-6:
            k += 1
            new_scene = True
        sc = tr.scenes[k]
        # interpolasi hanya antar sampel di scene yang sama
        ts = times[sc.i0:sc.i1]
        if not ts:
            continue
        j = min(max(int(np.searchsorted(ts, t, side="right")) - 1, 0), len(ts) - 1)
        if j + 1 < len(ts) and t >= ts[0]:
            u = (t - ts[j]) / (ts[j + 1] - ts[j])
            x = xs[sc.i0 + j] + (xs[sc.i0 + j + 1] - xs[sc.i0 + j]) * u
        else:
            x = xs[sc.i0 + j]
        xi = int(round(x)) & ~1
        # waktu perintah dimajukan sedikit (eps) supaya pembulatan tidak menunda 1 frame
        if new_scene and k > 0:
            tc = max(0.0, sc.start - eps)  # tepat di frame pertama shot baru
            lines.append(f"{tc:.4f} crop@main w {sc.cw}, crop@main h {sc.ch}, crop@main y {sc.cy}, crop@main x {xi};")
            if sc.mode == "split":
                (lx, ly), (rx, ry) = (_half_xy(tr, *p) for p in sc.split_xy)
                lines.append(f"{tc:.4f} crop@top x {lx}, crop@top y {ly}, crop@bot x {rx}, crop@bot y {ry};")
            last = xi
        elif xi != last:
            lines.append(f"{max(0.0, t - eps):.4f} crop@main x {xi};")
            last = xi
    path.write_text("\n".join(lines) + "\n")


def video_chain(tr: Track, cmd_file: str, out_w: int, out_h: int, fps: float = 30.0) -> str:
    """Filtergraph (tanpa label output akhir) — hasil di label [fv]."""
    x0 = int(tr.xs[0]) & ~1 if tr.xs else 0
    s0 = tr.scenes[0]
    main = (f"crop@main=w={s0.cw}:h={s0.ch}:x={x0}:y={s0.cy},"
            f"scale={out_w}:{out_h}:flags=lanczos,setsar=1")
    if not tr.has_split:
        return f"[0:v]sendcmd=f={cmd_file},{main}[fv]"
    hh = out_h // 2
    eps = 0.3 / fps
    enable = "+".join(f"between(t,{max(0.0, s.start - eps):.4f},{s.end - eps:.4f})"
                      for s in tr.scenes if s.mode == "split")
    s0s = tr.scenes[0]
    tx, ty, bx, by = 0, 0, 0, 0
    if s0s.mode == "split":
        (tx, ty), (bx, by) = (_half_xy(tr, *p) for p in s0s.split_xy)
    panel_t = f"w={tr.half_w}:h={tr.half_h}:x={tx}:y={ty}"
    panel_b = f"w={tr.half_w}:h={tr.half_h}:x={bx}:y={by}"
    return (f"[0:v]sendcmd=f={cmd_file},split=3[m][t][b];"
            f"[m]{main}[mv];"
            f"[t]crop@top={panel_t},scale={out_w}:{hh}:flags=lanczos,setsar=1[tv];"
            f"[b]crop@bot={panel_b},scale={out_w}:{out_h - hh}:flags=lanczos,setsar=1[bv];"
            f"[tv][bv]vstack,drawbox=x=0:y={hh - 3}:w={out_w}:h=6:color=black:t=fill[sv];"
            f"[mv][sv]overlay=0:0:enable='{enable}'[fv]")
