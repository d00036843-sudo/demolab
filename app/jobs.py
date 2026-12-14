"""Очередь разбора: два параллельных воркера, разбор в отдельном процессе."""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

import zstandard as zstd

from . import db

QUEUE: queue.Queue[tuple[str, str]] = queue.Queue()
WORKERS = 2
ROOT = Path(__file__).resolve().parent.parent


def enqueue(job_id: str, demo_path: str) -> None:
    QUEUE.put((job_id, demo_path))


def start() -> None:
    for i in range(WORKERS):
        threading.Thread(target=_loop, name=f"demolab-worker-{i}", daemon=True).start()


def _loop() -> None:
    while True:
        job_id, demo_path = QUEUE.get()
        try:
            _process(job_id, demo_path)
        except Exception as exc:  # noqa: BLE001
            db.set_status(job_id, "error", f"сбой разбора: {exc}")
        finally:
            QUEUE.task_done()


def _process(job_id: str, demo_path: str) -> None:
    db.set_status(job_id, "parsing")
    src = Path(demo_path)

    try:
        demo = _decompress(src)
    except Exception as exc:  # noqa: BLE001
        db.set_status(job_id, "error", f"не удалось распаковать демку: {exc}")
        src.unlink(missing_ok=True)
        return

    out = demo.with_suffix(".json")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "app.worker", str(demo), str(out)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        db.set_status(job_id, "error", "разбор занял больше 10 минут — демка слишком большая")
        demo.unlink(missing_ok=True)
        return

    if proc.returncode != 0 or not out.exists():
        message = (proc.stderr or "").strip().replace("DEMO_ERROR:", "")
        db.set_status(job_id, "error", message or "не удалось разобрать демку")
        demo.unlink(missing_ok=True)
        src.unlink(missing_ok=True)
        return

    try:
        report = json.loads(out.read_text(encoding="utf-8"))
    finally:
        out.unlink(missing_ok=True)
        demo.unlink(missing_ok=True)
        src.unlink(missing_ok=True)

    db.save_report(job_id, report, None)


def _decompress(src: Path) -> Path:
    if src.suffix.lower() != ".zst":
        return src
    dst = src.with_suffix("")
    dctx = zstd.ZstdDecompressor()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        dctx.copy_stream(fin, fout)
    return dst
