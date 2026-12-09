import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import config
from . import download as dl
from . import ytcaptions
from .render import render_clip
from .moments import select_clips
from .plan import parse_range
from . import audio, opening, social
from .boundaries import punctuate
from .polish import polish_words
from .transcribe import transcribe

PERF_FILE = config.DATA_DIR / "performance.json"


@dataclass
class Options:
    duration: str = "30-60"          # "min-max" detik, bebas (mis. 15-30, 40-50)
    count: int = 8                   # maks 30
    style: str = "auto"              # auto|funny|educational|opinion|emotional|motivation
    language: str = "id"             # id|en|mixed
    transcript: str = "auto"         # auto (caption YouTube, Whisper kalau tidak ada) | whisper
    subtitle: str | None = "bold_pop"
    sub_words: int = 0               # kata per baris subtitle; 0 = ikut gaya
    polish: bool = True              # koreksi ejaan subtitle pakai AI
    refine: bool = True              # AI merapikan awal & akhir tiap klip (penutup tuntas)
    ending: str = "fade"             # penutup: fade (hitam) | soft (suara saja) | cut
    cover: bool = True               # cover (frame terbaik + judul) di 0.5 dtk awal
    hook: bool = True                # opening title (teks hook) di detik-detik awal
    hook_style: str = "bar"          # bar (garis aksen + 2 warna) | highlight (blok warna) | box (kotak atas)
    accent: str = "lime"             # warna aksen opening title, subtitle gaya baru & kata penting di cover
    hook_pos: str = "middle"         # posisi opening title: middle | top
    captions: bool = True            # caption TikTok + judul/deskripsi/tag YouTube Shorts
    sfx: bool = True                 # whoosh di transisi cover, pop saat hook muncul
    music: bool = False              # musik latar dari ~/Movies/Clipper/music (auto-duck)
    music_volume: float = 0.2
    active_speaker: bool = True      # (beta) kamera ikut orang yang sedang bicara
    layout: str = "auto"             # auto|split|reaction|blur|crop|16:9
    noise_reduction: bool = False
    keywords: str = ""
    quality: bool = False
    learn: bool = True

    @classmethod
    def from_dict(cls, d: dict | None) -> "Options":
        d = d or {}
        o = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        o.count = max(1, min(30, int(o.count)))
        a, b = parse_range(o.duration)
        o.duration = f"{a}-{b}"
        o.sub_words = max(0, min(8, int(o.sub_words or 0)))
        o.music_volume = max(0.02, min(1.0, float(o.music_volume)))
        if o.hook_style not in opening.HOOK_STYLES:
            o.hook_style = "bar"
        if o.hook_pos not in opening.HOOK_POS:
            o.hook_pos = "middle"
        from .subtitles import STYLES as SUB_STYLES
        if o.subtitle == "none":
            o.subtitle = None
        if o.subtitle and o.subtitle not in SUB_STYLES:
            o.subtitle = "bold_pop"
        if o.accent not in opening.ACCENTS:
            o.accent = opening.accent_rgb(o.accent)   # hex bebas, atau fallback ke lime
        return o


@dataclass
class Job:
    url: str
    options: Options
    id: str = field(default_factory=lambda: time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    status: str = "queued"           # queued|running|done|error
    stage: str = ""
    progress: float = 0.0
    message: str = ""
    meta: dict = field(default_factory=dict)
    clips: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def to_dict(self):
        d = asdict(self)
        d["out_dir"] = str(config.OUTPUT_DIR / self.id)
        return d


# ---------- estimasi ----------
TOKENS_PER_MIN = 330  # ±140 kata/menit + label waktu, bahasa Indonesia


def estimate(duration_sec: float, opts: Options, has_captions: bool = False) -> dict:
    m = duration_sec / 60
    tin = m * TOKENS_PER_MIN + 1500
    whisper = not (has_captions and opts.transcript != "whisper")
    cost = m * config.PRICE_TRANSCRIBE_PER_MIN if whisper else 0.0
    cost += tin / 1e6 * config.PRICE_FAST_IN_PER_M + 3000 / 1e6 * config.PRICE_FAST_OUT_PER_M
    if opts.quality:
        cost += tin / 1e6 * config.PRICE_QUALITY_IN_PER_M + 3000 / 1e6 * config.PRICE_QUALITY_OUT_PER_M
    if opts.cover or opts.hook or opts.captions:
        # caption + teks cover/hook: ±1.500 token input & ±450 output per klip
        cost += opts.count * (1500 / 1e6 * config.PRICE_FAST_IN_PER_M + 450 / 1e6 * config.PRICE_FAST_OUT_PER_M)
    if opts.refine:
        # rapikan batas: ±1.800 token input & ±60 output per klip
        m_in, m_out = (config.PRICE_QUALITY_IN_PER_M, config.PRICE_QUALITY_OUT_PER_M) if opts.quality \
            else (config.PRICE_FAST_IN_PER_M, config.PRICE_FAST_OUT_PER_M)
        cost += opts.count * (1800 / 1e6 * m_in + 60 / 1e6 * m_out)
    if opts.polish and opts.subtitle:
        # koreksi subtitle: ±1.200 token input (prompt + kata bernomor) & ±300 output per klip
        cost += opts.count * (1200 / 1e6 * config.PRICE_FAST_IN_PER_M + 300 / 1e6 * config.PRICE_FAST_OUT_PER_M)
    # download per bagian ±2x realtime (3 paralel); Whisper ±25x realtime; caption YouTube instan
    clip_sec = sum(parse_range(opts.duration)) / 2
    seconds = (m * 60 / 25 if whisper else 5) + opts.count * clip_sec / 2 / 3 \
        + opts.count * (30 if opts.polish else 20) + (60 if opts.quality else 20)
    return {"cost_usd": round(cost, 2), "minutes": max(1, round(seconds / 60))}


# ---------- belajar dari performa ----------
def _load_perf() -> list[dict]:
    try:
        return json.loads(PERF_FILE.read_text())
    except Exception:
        return []


def record_performance(job: Job, idx: int, views: int):
    clip = job.clips[idx]
    data = [p for p in _load_perf() if not (p["job"] == job.id and p["idx"] == idx)]
    data.append({"job": job.id, "idx": idx, "views": int(views), "title": clip["title"], "text": clip["text"]})
    PERF_FILE.parent.mkdir(parents=True, exist_ok=True)
    PERF_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    clip["views"] = int(views)


def perf_examples() -> list[dict] | None:
    data = _load_perf()
    if len(data) < 6:
        return None
    data.sort(key=lambda p: p["views"], reverse=True)
    return ([{**p, "label": "good"} for p in data[:3]] +
            [{**p, "label": "bad"} for p in data[-3:]])


# ---------- pipeline ----------
def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()[:50] or "clip"


def speech_ranges(words: list[dict], start: float, end: float, gap: float = 0.4) -> list[tuple[float, float]]:
    """Gabungkan timestamp kata jadi rentang 'ada suara' (relatif awal klip)."""
    out: list[list[float]] = []
    for w in words:
        a, b = max(0.0, w["start"] - start), min(end, w["end"]) - start
        if b <= 0:
            continue
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def fetch_section(url: str, info: dict, fut) -> tuple[str, float]:
    """Hasil download bagian klip. Gagal → fallback download video penuh (sekali, lalu dipakai semua)."""
    try:
        return fut.result()
    except Exception as e:
        import logging
        logging.getLogger("clipper.pipeline").warning("download bagian gagal, download penuh: %s", e)
        return dl.download(url)["path"], 0.0


def load_transcript(url: str, info: dict, o: Options, api_key: str | None, cb=None) -> dict:
    """Caption YouTube dulu (gratis, instan). Tidak ada / user pilih Whisper → audio saja + Whisper."""
    workdir = dl.video_dir(info["id"])
    if o.transcript != "whisper":
        cache = workdir / f"transcript_yt_{o.language}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        if cb:
            cb(0.2, "ambil caption YouTube")
        tr = ytcaptions.fetch(info, o.language)
        if tr:
            cache.write_text(json.dumps(tr, ensure_ascii=False))
            return tr
    full = workdir / "source.mp4"            # video penuh dari versi lama masih di cache
    if full.exists():
        src = full
    else:
        if cb:
            cb(0.05, "caption YouTube tidak ada · download audio untuk Whisper")
        src = dl.audio_only(url, info)
    tr = transcribe(str(src), workdir, o.language, api_key,
                    on_progress=(lambda p: cb(0.2 + 0.8 * p, "transkrip Whisper")) if cb else None,
                    title=info.get("title") or "")
    tr.setdefault("source", "whisper")
    return tr


_TOK = re.compile(r"^(.*?)([.,?!]*)$")


def _tokens(text: str) -> list[tuple[str, str]]:
    """'Kenapa kamu lelah?' → [('Kenapa',''), ('kamu',''), ('lelah','?')]."""
    out: list[tuple[str, str]] = []
    for t in text.split():
        core, p = _TOK.match(t).groups()
        if core:
            out.append((core, p[:1]))
        elif p and out:
            out[-1] = (out[-1][0], p[:1])
    return out


def apply_sub_edits(words: list[dict], edits: list[dict] | None) -> list[dict]:
    """Koreksi subtitle manual dari editor. Tiap edit = {start, end, text} (detik absolut video):
    kata yang mulai di [start, end] diganti teks baru. Jumlah kata sama → timing per kata tetap;
    beda → durasi baris dibagi ke kata baru sesuai panjangnya. Teks kosong = baris dihapus."""
    if not edits:
        return words
    out = list(words)
    for e in sorted(edits, key=lambda e: float(e["start"])):
        a, b = float(e["start"]) - 0.01, float(e["end"]) + 0.01
        idx = [i for i, w in enumerate(out) if a <= w["start"] <= b]
        if not idx:
            continue
        old = out[idx[0]:idx[-1] + 1]
        toks = _tokens(str(e.get("text") or ""))
        if len(toks) == len(old):
            new = [{**w, "word": t, "p": p} for w, (t, p) in zip(old, toks)]
        elif toks:
            s0, s1 = old[0]["start"], old[-1]["end"]
            weights = [len(t) + 2 for t, _ in toks]
            total, t0, new = sum(weights), s0, []
            for (tw, p), wt in zip(toks, weights):
                d = (s1 - s0) * wt / total
                new.append({"word": tw, "start": round(t0, 3), "end": round(t0 + d, 3), "p": p})
                t0 += d
        else:
            new = []
        out = out[:idx[0]] + new + out[idx[-1] + 1:]
    return out


def produce_clip(job: Job, c: dict, all_words: list[dict], info: dict, o: Options, api_key: str | None,
                 ctx: dict, workdir: Path, sec=None, label: str = "klip", regen_social: bool = True,
                 keep_texts: bool = False) -> None:
    """Koreksi subtitle → teks cover/hook/caption → download bagian → render. Mengisi field klip.
    regen_social=False: pakai teks yang sudah ada. keep_texts=True: caption diperbarui, tapi teks
    cover/hook hasil edit user tidak ditimpa."""
    job_dir = config.OUTPUT_DIR / job.id
    name = c["dir"]
    words = [w for w in all_words if w["end"] > c["start"] and w["start"] < c["end"]]
    if o.polish and o.subtitle:
        job.message = f"koreksi subtitle {label}"
        fixed = polish_words(words, ctx, api_key, cache_dir=workdir)
        c["fixes"] = sum(1 for a, b in zip(words, fixed) if a["word"] != b["word"]) + abs(len(fixed) - len(words))
        words = fixed
    out = job_dir / name
    out.mkdir(parents=True, exist_ok=True)
    # dasar untuk editor teks subtitle (sesudah koreksi AI, sebelum koreksi manual)
    (out / "words.json").write_text(json.dumps(
        [{k: w.get(k) for k in ("word", "start", "end", "p")} for w in words
         if c["start"] - 0.01 <= w["start"] < c["end"]], ensure_ascii=False))
    words = apply_sub_edits(words, c.get("sub_edits"))
    c["text"] = " ".join(w["word"] for w in words if c["start"] <= w["start"] < c["end"])
    if regen_social and (o.cover or o.hook or o.captions):
        job.message = f"caption & cover {label}"
        s = social.generate(c, c["text"], ctx, api_key, cache_dir=workdir)
        if not keep_texts or not c.get("cover_text"):
            c["cover_text"] = s["cover_text"]
        if not keep_texts or not c.get("hook_text"):
            c["hook_text"] = s["hook_text"]
        if o.captions:
            c["social"] = s
    job.message = f"download bagian {label}"
    if sec is None:
        from concurrent.futures import Future
        sec = Future()
        try:
            sec.set_result(dl.section(job.url, info, c["start"], c["end"]))
        except Exception as e:
            sec.set_exception(e)
    src, off = fetch_section(job.url, info, sec)
    job.message = f"render {label}"
    for old in ("cover.png", "cover.jpg", "caption.txt"):   # render ulang tanpa cover → jangan sisakan yang lama
        (out / old).unlink(missing_ok=True)
    music = audio.pick_music(f"{job.id}-{name}") if o.music else None
    render_clip(src, out, c, words, src_offset=off, layout=o.layout, subtitle_style=o.subtitle,
                noise_reduction=o.noise_reduction, sub_words=o.sub_words,
                cover_text=c.get("cover_text") if o.cover else None,
                hook_text=c.get("hook_text") if o.hook else None,
                music=music, music_volume=o.music_volume, sfx=o.sfx,
                speech=speech_ranges(words, c["start"], c["end"]), active_speaker=o.active_speaker,
                ending=o.ending, hook_style=o.hook_style, accent=o.accent, hook_pos=o.hook_pos)
    if o.captions and c.get("social"):
        (out / "caption.txt").write_text(social.caption_txt(c["social"]), encoding="utf-8")
    c["cover"] = f"{job.id}/{name}/cover.jpg" if (out / "cover.jpg").exists() else None
    c["file"] = f"{job.id}/{name}/clip.mp4"
    c["thumb"] = f"{job.id}/{name}/thumb.jpg"
    c["rev"] = int(time.time())          # cache-buster untuk UI setelah render ulang


# opsi yang boleh diubah per klip dari editor (sisanya ikut opsi job)
CLIP_OPTS = ("layout", "subtitle", "sub_words", "hook", "hook_style", "hook_pos", "accent", "cover",
             "ending", "active_speaker", "sfx", "music", "polish")


def clip_options(job: Job, c: dict) -> Options:
    return Options.from_dict({**asdict(job.options), **(c.get("edit") or {})})


def rerender_clip(job: Job, idx: int, edit: dict, api_key: str | None = None):
    """Render ulang 1 klip dengan rentang / teks / gaya baru. Video tidak diproses ulang dari awal:
    transkrip dari cache, hanya bagian klip yang didownload."""
    api_key = api_key or os.getenv("OPENAI_API_KEY")
    c = job.clips[idx]
    c["status"], c["error"] = "rendering", None
    try:
        e = dict(c.get("edit") or {})
        e.update({k: v for k, v in edit.items() if k in CLIP_OPTS})
        c["edit"] = e
        o = clip_options(job, c)
        if o.subtitle == "none":
            o.subtitle = None
        range_changed = False
        if "start" in edit and "end" in edit:
            a, b = float(edit["start"]), float(edit["end"])
            if b - a < 3:
                raise RuntimeError("Klip minimal 3 detik")
            range_changed = abs(a - c["start"]) > 0.05 or abs(b - c["end"]) > 0.05
            c["start"], c["end"] = round(a, 3), round(b, 3)
        if isinstance(edit.get("sub_edits"), list):
            c["sub_edits"] = [{"start": round(float(x["start"]), 3), "end": round(float(x["end"]), 3),
                               "text": str(x.get("text") or "").strip()[:300]}
                              for x in edit["sub_edits"] if "start" in x and "end" in x]
        for k in ("hook_text", "cover_text"):
            if k in edit and edit[k] is not None:
                c[k] = edit[k]
                c["texts_edited"] = True
        job.message = f"render ulang klip {idx + 1}"
        info = dl.extract(job.url)
        tr = load_transcript(job.url, info, job.options, api_key)
        punctuate(tr["words"], tr["segments"])
        workdir = dl.video_dir(info["id"])
        ctx = {"Judul": info.get("title"), "Channel": info.get("channel"), "Kata kunci": job.options.keywords}
        # rentang berubah → caption sosial dibuat ulang; teks hook/cover yang ada tetap dipakai
        produce_clip(job, c, tr["words"], info, o, api_key, ctx, workdir, label=f"klip {idx + 1}",
                     regen_social=range_changed or not c.get("hook_text"),
                     keep_texts=True)   # hook/cover hanya berubah lewat edit user / tombol "buat ulang AI"
        c["status"] = "done"
    except Exception as ex:
        c["status"], c["error"] = "error", str(ex)
        raise
    finally:
        job.message = ""
        (config.OUTPUT_DIR / job.id / "job.json").write_text(json.dumps(job.to_dict(), ensure_ascii=False, indent=2))


def run_job(job: Job, api_key: str | None = None):
    api_key = api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OpenAI API key belum di-set (Settings → API Key)")
    config.ensure_dirs()
    o = job.options
    job.status = "running"

    def stage(name, lo, hi):
        job.stage = name

        def cb(p, msg=None):
            job.progress = round(lo + (hi - lo) * p, 3)
            job.message = msg or ""
        cb(0)
        return cb

    cb = stage("download", 0.0, 0.1)
    cb(0.3, "membaca info video")
    info = dl.extract(job.url)
    meta = dl.meta_of(info)
    job.meta = {**job.meta, **meta}
    workdir = dl.video_dir(meta["id"])

    cb = stage("transcribe", 0.1, 0.5)
    tr = load_transcript(job.url, info, o, api_key, cb)
    job.meta["transcript"] = tr.get("source", "whisper")

    # kata dari Whisper tanpa tanda baca → ambil dari segmen (untuk batas kalimat & subtitle)
    punctuate(tr["words"], tr["segments"])

    sel = stage("select", 0.5, 0.6)
    clips = select_clips(tr, n=o.count, duration=o.duration, style=o.style, keywords=o.keywords,
                         quality=o.quality, examples=perf_examples() if o.learn else None, api_key=api_key,
                         refine_bounds=o.refine, cache_dir=workdir,
                         on_progress=lambda p: sel(p, "merapikan awal & akhir klip"))
    if not clips:
        raise RuntimeError("AI tidak menemukan momen yang cocok. Coba durasi/gaya lain.")

    job_dir = config.OUTPUT_DIR / job.id
    job_dir.mkdir(parents=True, exist_ok=True)
    cb = stage("render", 0.6, 1.0)
    # download HANYA bagian klip, 3 sekaligus di background selagi klip sebelumnya dirender
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=3)
    secs = [pool.submit(dl.section, job.url, info, c["start"], c["end"]) for c in clips]
    ctx = {"Judul": meta.get("title"), "Channel": meta.get("channel"), "Kata kunci": o.keywords}
    for i, c in enumerate(clips):
        c["dir"] = f"{i + 1:02d}-{_slug(c['title'])}"
        produce_clip(job, c, tr["words"], info, o, api_key, ctx, workdir, secs[i],
                     label=f"klip {i + 1}/{len(clips)}")
        job.clips.append(c)
        cb((i + 1) / len(clips))

    pool.shutdown(wait=False)
    job.stage, job.status, job.progress, job.message = "done", "done", 1.0, ""
    (job_dir / "job.json").write_text(json.dumps(job.to_dict(), ensure_ascii=False, indent=2))
