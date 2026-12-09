import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import config
from .download import download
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
    subtitle: str | None = "bold_pop"
    sub_words: int = 0               # kata per baris subtitle; 0 = ikut gaya
    polish: bool = True              # koreksi ejaan subtitle pakai AI
    refine: bool = True              # AI merapikan awal & akhir tiap klip (penutup tuntas)
    ending: str = "fade"             # penutup: fade (hitam) | soft (suara saja) | cut
    cover: bool = True               # cover (frame terbaik + judul) di 0.5 dtk awal
    hook: bool = True                # opening title (teks hook) di detik-detik awal
    hook_style: str = "bar"          # bar (garis aksen + 2 warna) | highlight (blok warna) | box (kotak atas)
    accent: str = "lime"             # warna aksen opening title & kata penting di cover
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


def estimate(duration_sec: float, opts: Options) -> dict:
    m = duration_sec / 60
    tin = m * TOKENS_PER_MIN + 1500
    cost = m * config.PRICE_TRANSCRIBE_PER_MIN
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
    seconds = m * 60 / 15 + m * 60 / 25 + opts.count * (30 if opts.polish else 20) + (60 if opts.quality else 20)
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

    meta = download(job.url, on_progress=stage("download", 0.0, 0.25),
                    on_meta=lambda m: job.meta.update(m))
    job.meta = meta
    workdir = Path(meta["path"]).parent

    tr = transcribe(meta["path"], workdir, o.language, api_key, on_progress=stage("transcribe", 0.25, 0.5),
                    title=meta.get("title") or "")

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
    ctx = {"Judul": meta.get("title"), "Channel": meta.get("channel"), "Kata kunci": o.keywords}
    for i, c in enumerate(clips):
        name = f"{i + 1:02d}-{_slug(c['title'])}"
        words = [w for w in tr["words"] if w["end"] > c["start"] and w["start"] < c["end"]]
        if o.polish and o.subtitle:
            job.message = f"koreksi subtitle klip {i + 1}/{len(clips)}"
            fixed = polish_words(words, ctx, api_key, cache_dir=workdir)
            c["fixes"] = sum(1 for a, b in zip(words, fixed) if a["word"] != b["word"]) + abs(len(fixed) - len(words))
            words = fixed
        c["text"] = " ".join(w["word"] for w in words if c["start"] <= w["start"] < c["end"])
        s = None
        if o.cover or o.hook or o.captions:
            job.message = f"caption & cover klip {i + 1}/{len(clips)}"
            s = social.generate(c, c["text"], ctx, api_key, cache_dir=workdir)
            if o.captions:
                c["social"] = s
        job.message = f"render klip {i + 1}/{len(clips)}"
        music = audio.pick_music(f"{job.id}-{i}") if o.music else None
        render_clip(meta["path"], job_dir / name, c, words, layout=o.layout, subtitle_style=o.subtitle,
                    noise_reduction=o.noise_reduction, sub_words=o.sub_words,
                    cover_text=s["cover_text"] if (s and o.cover) else None,
                    hook_text=s["hook_text"] if (s and o.hook) else None,
                    music=music, music_volume=o.music_volume, sfx=o.sfx,
                    speech=speech_ranges(words, c["start"], c["end"]), active_speaker=o.active_speaker,
                    ending=o.ending, hook_style=o.hook_style, accent=o.accent)
        if o.captions and s:
            (job_dir / name / "caption.txt").write_text(social.caption_txt(s), encoding="utf-8")
        if (job_dir / name / "cover.jpg").exists():
            c["cover"] = f"{job.id}/{name}/cover.jpg"
        c["dir"] = name
        c["file"] = f"{job.id}/{name}/clip.mp4"
        c["thumb"] = f"{job.id}/{name}/thumb.jpg"
        job.clips.append(c)
        cb((i + 1) / len(clips))

    job.stage, job.status, job.progress, job.message = "done", "done", 1.0, ""
    (job_dir / "job.json").write_text(json.dumps(job.to_dict(), ensure_ascii=False, indent=2))
