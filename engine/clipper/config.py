import os
import shutil
import sys
from pathlib import Path

ENGINE_VERSION = "0.1.0"

# Model OpenAI (bisa dioverride lewat env)
MODEL_FAST = os.getenv("CLIPPER_MODEL_FAST", "gpt-5-mini")
MODEL_QUALITY = os.getenv("CLIPPER_MODEL_QUALITY", "gpt-5.5")
MODEL_TRANSCRIBE = os.getenv("CLIPPER_MODEL_TRANSCRIBE", "whisper-1")

# Harga kasar untuk estimasi (USD). Sesuaikan dengan pricing OpenAI terbaru.
PRICE_TRANSCRIBE_PER_MIN = float(os.getenv("CLIPPER_PRICE_TRANSCRIBE", "0.006"))
PRICE_FAST_IN_PER_M = float(os.getenv("CLIPPER_PRICE_FAST_IN", "0.25"))
PRICE_FAST_OUT_PER_M = float(os.getenv("CLIPPER_PRICE_FAST_OUT", "2.0"))
PRICE_QUALITY_IN_PER_M = float(os.getenv("CLIPPER_PRICE_QUALITY_IN", "5.0"))
PRICE_QUALITY_OUT_PER_M = float(os.getenv("CLIPPER_PRICE_QUALITY_OUT", "30.0"))

HOME = Path.home()
from .osutil import EXE, IS_MAC, default_data_dir  # noqa: E402

DATA_DIR = Path(os.getenv("CLIPPER_DATA_DIR", default_data_dir()))
CACHE_DIR = DATA_DIR / ".cache"   # source video + transkrip, per video id
OUTPUT_DIR = DATA_DIR / "jobs"    # hasil klip per job


def _bin_dir() -> Path:
    # Saat dibundle (PyInstaller) engine sejajar dengan ffmpeg/ffprobe/deno:
    # macOS Clipper.app/Contents/MacOS, Windows folder instalasi (C:\\Program Files\\Clipper)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_bin(name: str) -> str:
    env = os.getenv(f"CLIPPER_{name.upper()}")
    if env:
        return env
    local = _bin_dir() / f"{name}{EXE}"
    if local.exists():
        return str(local)
    if IS_MAC:
        # Homebrew: formula `ffmpeg` sekarang minimal (tanpa libass) → utamakan `ffmpeg-full` (keg-only)
        for prefix in ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"):
            p = Path(prefix) / name
            if p.exists():
                return str(p)
    found = shutil.which(name)
    # app tidak mewarisi PATH shell → cek lokasi umum secara eksplisit
    extra = ["/opt/homebrew/bin", "/usr/local/bin", str(HOME / ".deno/bin")]
    if EXE:
        extra += [str(HOME / ".deno" / "bin")]
    for d in extra:
        if not found and (Path(d) / f"{name}{EXE}").exists():
            found = str(Path(d) / f"{name}{EXE}")
    if not found:
        hint = f"brew install {name}" if IS_MAC else f"letakkan {name}{EXE} di folder aplikasi atau PATH"
        raise RuntimeError(f"{name} tidak ditemukan. {hint}")
    return found


def assets_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets"


def ensure_dirs():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
