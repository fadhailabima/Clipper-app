import json
import os
from pathlib import Path

from openai import OpenAI

from . import ffmpeg
from .config import MODEL_TRANSCRIBE

MAX_BYTES = 24 * 1024 * 1024   # limit API 25 MB
CHUNK_SEC = 20 * 60            # 20 menit @32kbps ≈ 4.8 MB

LANG_MAP = {"id": "id", "en": "en", "mixed": None}


def _extract_chunks(src: str, workdir: Path, duration: float) -> list[tuple[Path, float]]:
    full = workdir / "audio.mp3"
    if not full.exists():
        ffmpeg.run(["-i", src, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(full)])
    if full.stat().st_size <= MAX_BYTES:
        return [(full, 0.0)]
    chunks, start, i = [], 0.0, 0
    while start < duration:
        p = workdir / f"audio_{i:03d}.mp3"
        if not p.exists():
            ffmpeg.run(["-ss", str(start), "-t", str(CHUNK_SEC), "-i", str(full), "-c", "copy", str(p)])
        chunks.append((p, start))
        start += CHUNK_SEC
        i += 1
    return chunks


# Whisper "prompt" mengarahkan gaya penulisan: istilah Inggris tetap dieja Inggris
PROMPT_ID = ("Obrolan santai bahasa Indonesia yang bercampur istilah bahasa Inggris. "
             "Istilah Inggris ditulis dengan ejaan Inggris, misalnya: course record, chasing, "
             "meeting, deadline, challenge, personal best, content creator.")


def transcribe(src: str, workdir: Path, language: str = "id", api_key: str | None = None,
               on_progress=None, title: str = "") -> dict:
    """Return {"words":[{word,start,end}], "segments":[{start,end,text}]}. Di-cache per video+bahasa."""
    cache = workdir / f"transcript_{language}.json"
    if cache.exists():
        return json.loads(cache.read_text())

    client = OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))
    duration = ffmpeg.probe(src)["duration"]
    chunks = _extract_chunks(src, workdir, duration)

    words, segments = [], []
    for idx, (path, offset) in enumerate(chunks):
        kwargs = dict(
            model=MODEL_TRANSCRIBE,
            response_format="verbose_json",
            timestamp_granularities=["word", "segment"],
        )
        lang = LANG_MAP.get(language)
        if lang:
            kwargs["language"] = lang
        if language in ("id", "mixed"):
            kwargs["prompt"] = (f"{title}. " if title else "") + PROMPT_ID
        with open(path, "rb") as f:
            tr = client.audio.transcriptions.create(file=f, **kwargs)
        for w in tr.words or []:
            words.append({"word": w.word.strip(), "start": round(w.start + offset, 3),
                          "end": round(w.end + offset, 3)})
        for s in tr.segments or []:
            segments.append({"start": round(s.start + offset, 3), "end": round(s.end + offset, 3),
                             "text": s.text.strip()})
        if on_progress:
            on_progress((idx + 1) / len(chunks))

    result = {"language": language, "duration": duration, "words": words, "segments": segments}
    cache.write_text(json.dumps(result, ensure_ascii=False))
    return result
