"""Hal-hal yang beda per sistem operasi (macOS / Windows / Linux), dikumpulkan di satu tempat."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""


def default_data_dir() -> Path:
    """macOS: ~/Movies/Clipper · Windows/Linux: ~/Videos/Clipper."""
    home = Path.home()
    return home / ("Movies" if IS_MAC else "Videos") / "Clipper"


def hide_child_consoles() -> None:
    """Windows: engine jalan tanpa console (disembunyikan Tauri). Tanpa ini, setiap proses anak
    (ffmpeg, ffprobe, deno dari yt-dlp) memunculkan jendela console hitam yang berkedip.
    Dipasang sekali saat engine start, berlaku untuk semua subprocess termasuk milik yt-dlp."""
    if not IS_WIN or getattr(subprocess.Popen, "_clipper_patched", False):
        return
    flag = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    orig_init = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | flag
        orig_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = init
    subprocess.Popen._clipper_patched = True


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if IS_WIN:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        SYNCHRONIZE, WAIT_TIMEOUT = 0x00100000, 0x00000102
        h = k32.OpenProcess(SYNCHRONIZE, False, pid)
        if not h:
            return False
        try:
            return k32.WaitForSingleObject(h, 0) == WAIT_TIMEOUT
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)          # sinyal 0 = cek saja (aman di macOS/Linux; JANGAN dipakai di Windows)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def reveal(path: Path) -> None:
    """Tampilkan file/folder di Finder / Explorer (file-nya terpilih)."""
    p = str(path)
    if IS_MAC:
        subprocess.Popen(["open", "-R", p])
    elif IS_WIN:
        subprocess.Popen(["explorer", f"/select,{p}"] if path.is_file() else ["explorer", p])
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])


def open_folder(path: Path) -> None:
    if IS_MAC:
        subprocess.Popen(["open", str(path)])
    elif IS_WIN:
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)])


def ffmpeg_filter_path(path: Path) -> str:
    """Path untuk dipakai di dalam filtergraph ffmpeg (mis. fontsdir). Di Windows, 'C:\\x' merusak
    parser filter (':' = pemisah opsi) → pakai garis miring biasa & escape titik dua."""
    return path.as_posix().replace(":", "\\:") if IS_WIN else str(path)


def fontsdir_opt(fonts: Path) -> str:
    """Opsi ':fontsdir=...' untuk filter ass, hanya kalau folder font berisi file font."""
    if not fonts.is_dir() or not any(f.suffix.lower() in (".ttf", ".otf", ".ttc") for f in fonts.iterdir()):
        return ""
    return f":fontsdir='{ffmpeg_filter_path(fonts)}'"
