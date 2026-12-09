"""Entry point engine.

  python main.py serve --port 8765
  python main.py run "https://youtu.be/xxxx" --count 5 --style funny
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time


def _watch_parent(pid: int | None = None):
    """Matikan engine kalau app (Tauri) mati, supaya port tidak nyangkut.
    pid: PID app yang dikirim Tauri (--parent-pid). Penting di Windows: di sana proses yatim tidak
    berganti parent, dan engine PyInstaller punya proses peluncur di antaranya."""
    from clipper.osutil import pid_alive
    ppid = os.getppid()
    while True:
        time.sleep(1)
        if pid is not None:
            if not pid_alive(pid):
                os._exit(0)
        elif os.getppid() != ppid or not pid_alive(ppid):
            os._exit(0)


def main():
    ap = argparse.ArgumentParser(prog="clipper-engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--watch-parent", action="store_true")
    s.add_argument("--parent-pid", type=int, default=None)

    r = sub.add_parser("run")
    r.add_argument("url")
    r.add_argument("--count", type=int, default=0, help="0 = ikut rekomendasi")
    r.add_argument("--sub-words", type=int, default=0, help="kata per baris subtitle (0 = ikut gaya)")
    r.add_argument("--no-polish", action="store_true", help="matikan koreksi ejaan subtitle")
    r.add_argument("--duration", default="auto", help="'auto' (rekomendasi) atau 'min-max' detik, mis. 40-50")
    r.add_argument("--style", default="auto")
    r.add_argument("--language", default="id", choices=["id", "en", "mixed"])
    r.add_argument("--subtitle", default="bold_pop")
    r.add_argument("--layout", default="auto", help="auto|split|reaction (streaming game)|blur|crop|16:9")
    r.add_argument("--keywords", default="")
    r.add_argument("--quality", action="store_true")
    r.add_argument("--noise", action="store_true")
    r.add_argument("--hook-style", default="bar",
                   choices=["bar", "highlight", "box", "tape", "stamp", "ticker", "neon", "serif", "sticker"],
                   help="gaya opening title (default: bar = garis aksen + 2 warna)")
    r.add_argument("--whisper", action="store_true", help="paksa Whisper (abaikan caption YouTube)")
    r.add_argument("--accent", default="lime", help="warna aksen: lime|yellow|cyan|pink|orange atau hex #RRGGBB")

    a = ap.parse_args()

    if a.cmd == "serve":
        if a.watch_parent:
            threading.Thread(target=_watch_parent, args=(a.parent_pid,), daemon=True).start()
        import uvicorn
        from clipper.server import app
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="info")
        return

    from clipper.pipeline import Job, Options, run_job
    duration, count = a.duration, a.count
    if duration == "auto" or not count:
        from clipper.download import probe
        from clipper.plan import plan
        p = plan(probe(a.url)["duration"], None if duration == "auto" else duration)
        duration, count = p["duration"], count or p["count"]
        print(p["note"])
    opts = Options(duration=duration, count=count, style=a.style, language=a.language,
                   sub_words=a.sub_words, polish=not a.no_polish,
                   subtitle=None if a.subtitle == "none" else a.subtitle, layout=a.layout,
                   keywords=a.keywords, quality=a.quality, noise_reduction=a.noise,
                   hook_style=a.hook_style, accent=a.accent,
                   transcript="whisper" if a.whisper else "auto")
    job = Job(url=a.url, options=opts)

    def progress():
        while job.status in ("queued", "running"):
            print(f"\r[{job.stage:<10}] {job.progress * 100:5.1f}%", end="", flush=True)
            time.sleep(0.5)

    t = threading.Thread(target=progress, daemon=True)
    t.start()
    run_job(job)
    t.join(timeout=1)
    print()
    print(json.dumps(job.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
