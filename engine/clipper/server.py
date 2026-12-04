import json
import os
import queue
import subprocess
import threading
import traceback

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .download import probe
from .pipeline import Job, Options, estimate, record_performance, run_job
from .plan import plan as make_plan

config.ensure_dirs()
app = FastAPI(title="Clipper Engine", version=config.ENGINE_VERSION)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/media", StaticFiles(directory=config.OUTPUT_DIR), name="media")

STATE = {"api_key": os.getenv("OPENAI_API_KEY")}
JOBS: dict[str, Job] = {}
Q: "queue.Queue[Job]" = queue.Queue()


def _load_history():
    for f in sorted(config.OUTPUT_DIR.glob("*/job.json")):
        try:
            d = json.loads(f.read_text())
            d.pop("out_dir", None)
            d["options"] = Options.from_dict(d.get("options"))
            job = Job(**d)
            if job.status in ("queued", "running"):  # job.json lama (sebelum fix) tersimpan sebelum status done
                job.status, job.stage, job.progress, job.message = ("done", "done", 1.0, "") if job.clips else \
                    ("error", job.stage, job.progress, "Engine berhenti sebelum job selesai. Klik Coba lagi.")
            JOBS[job.id] = job
        except Exception:
            pass


def _friendly_error(e: Exception) -> str:
    """Terjemahkan error umum (terutama OpenAI) jadi pesan yang bisa ditindaklanjuti."""
    import openai
    if isinstance(e, openai.AuthenticationError):
        return "API key OpenAI ditolak. Ganti lewat tombol API Key (pojok kanan atas), lalu klik Coba lagi."
    if isinstance(e, openai.RateLimitError):
        if "insufficient_quota" in str(e):
            return "Saldo/kuota OpenAI habis. Isi billing di platform.openai.com, lalu klik Coba lagi."
        return "Kena rate limit OpenAI. Tunggu sebentar, lalu klik Coba lagi."
    if isinstance(e, openai.NotFoundError) and "model" in str(e).lower():
        return f"Model tidak tersedia di akun OpenAI-mu: {e}. Ganti lewat env CLIPPER_MODEL_FAST / CLIPPER_MODEL_QUALITY."
    if isinstance(e, openai.APIConnectionError):
        return "Tidak bisa terhubung ke OpenAI. Cek koneksi internet, lalu klik Coba lagi."
    return str(e)


def _check_key(key: str) -> None:
    """Validasi key ke OpenAI (list models: gratis). Raise HTTPException kalau ditolak."""
    import openai
    if not key.startswith("sk-"):
        raise HTTPException(400, "Ini bukan API key OpenAI. Key OpenAI diawali 'sk-' (biasanya 'sk-proj-…').")
    try:
        openai.OpenAI(api_key=key, timeout=15, max_retries=0).models.list()
    except openai.AuthenticationError:
        raise HTTPException(400, "API key ditolak OpenAI. Cek lagi di platform.openai.com/api-keys.")
    except Exception:
        pass  # offline / error lain: jangan blokir, nanti ketahuan saat job jalan


def _worker():
    while True:
        job = Q.get()
        try:
            run_job(job, STATE["api_key"])
        except Exception as e:
            traceback.print_exc()
            job.status, job.message = "error", _friendly_error(e)
        finally:
            Q.task_done()


_load_history()
threading.Thread(target=_worker, daemon=True).start()


class ConfigIn(BaseModel):
    openai_api_key: str | None = None


class ProbeIn(BaseModel):
    url: str
    options: dict | None = None


class JobIn(BaseModel):
    url: str
    options: dict | None = None


class PerfIn(BaseModel):
    views: int


class RevealIn(BaseModel):
    path: str


@app.get("/health")
def health():
    return {"ok": True, "version": config.ENGINE_VERSION, "has_key": bool(STATE["api_key"]),
            "data_dir": str(config.DATA_DIR)}


@app.post("/config")
def set_config(body: ConfigIn):
    if body.openai_api_key is not None:
        key = body.openai_api_key.strip()
        if key:
            _check_key(key)
        STATE["api_key"] = key or None
    return {"has_key": bool(STATE["api_key"])}


@app.post("/probe")
def do_probe(body: ProbeIn):
    try:
        meta = probe(body.url)
    except Exception as e:
        raise HTTPException(400, f"Link tidak valid / gagal dibaca: {e}")
    return {**meta, "estimate": estimate(meta["duration"], Options.from_dict(body.options)),
            "plan": make_plan(meta["duration"])}


class PlanIn(BaseModel):
    duration_sec: float
    duration: str | None = None      # None = rekomendasi; "40-50" = manual
    options: dict | None = None


@app.post("/plan")
def do_plan(body: PlanIn):
    """Hitung rekomendasi jumlah klip + estimasi biaya (tanpa akses YouTube, instan)."""
    p = make_plan(body.duration_sec, body.duration)
    opts = Options.from_dict({**(body.options or {}), "duration": p["duration"]})
    return {**p, "estimate": estimate(body.duration_sec, opts)}


@app.post("/jobs")
def create_job(body: JobIn):
    job = Job(url=body.url, options=Options.from_dict(body.options))
    JOBS[job.id] = job
    Q.put(job)
    return job.to_dict()


@app.post("/jobs/{job_id}/retry")
def retry_job(job_id: str):
    """Jalankan ulang job gagal dengan opsi sama. Video & transkrip sudah di-cache → tidak download ulang."""
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan")
    if job.status in ("queued", "running"):
        raise HTTPException(400, "Job masih berjalan")
    job.status, job.stage, job.progress, job.message, job.clips = "queued", "", 0.0, "", []
    Q.put(job)
    return job.to_dict()


@app.get("/jobs")
def list_jobs():
    return [j.to_dict() for j in sorted(JOBS.values(), key=lambda j: -j.created_at)]


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job tidak ditemukan")
    return JOBS[job_id].to_dict()


@app.post("/jobs/{job_id}/clips/{idx}/performance")
def set_performance(job_id: str, idx: int, body: PerfIn):
    job = JOBS.get(job_id)
    if not job or idx >= len(job.clips):
        raise HTTPException(404, "Klip tidak ditemukan")
    record_performance(job, idx, body.views)
    (config.OUTPUT_DIR / job.id / "job.json").write_text(json.dumps(job.to_dict(), ensure_ascii=False, indent=2))
    return job.clips[idx]


@app.get("/music")
def music_info():
    """Isi folder musik latar (untuk UI)."""
    from . import audio
    audio.MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    return {"dir": str(audio.MUSIC_DIR), "tracks": [p.name for p in audio.music_tracks()]}


@app.post("/music/open")
def music_open():
    from . import audio
    audio.MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    from .osutil import open_folder
    open_folder(audio.MUSIC_DIR)
    return {"ok": True}


@app.post("/reveal")
def reveal(body: RevealIn):
    p = (config.OUTPUT_DIR / body.path).resolve()
    if config.OUTPUT_DIR.resolve() not in p.parents and p != config.OUTPUT_DIR.resolve():
        raise HTTPException(400, "Path di luar folder output")
    from .osutil import reveal as os_reveal
    os_reveal(p)
    return {"ok": True}
