"""Хранилище: SQLite, без сервера. Отчёт живёт как JSON в строке задания."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "demolab.db"

TTL_SECONDS = 24 * 60 * 60


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                status TEXT NOT NULL,
                error TEXT,
                demo_name TEXT,
                demo_path TEXT,
                map TEXT,
                report_json TEXT,
                profile_id TEXT,
                picked_steamid TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_jobs_profile ON jobs(profile_id);

            CREATE TABLE IF NOT EXISTS matches (
                job_id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                map TEXT NOT NULL,
                created_at REAL NOT NULL,
                kills INTEGER NOT NULL,
                deaths INTEGER NOT NULL,
                adr REAL NOT NULL,
                rating REAL NOT NULL,
                won INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_matches_profile ON matches(profile_id);
            """
        )


def create_job(job_id: str, demo_name: str, demo_path: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO jobs (id, created_at, status, demo_name, demo_path) VALUES (?, ?, 'queued', ?, ?)",
            (job_id, time.time(), demo_name, demo_path),
        )


def set_status(job_id: str, status: str, error: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, error = ? WHERE id = ?", (status, error, job_id)
        )


def save_report(job_id: str, report: dict, demo_path: str | None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'done', report_json = ?, map = ?, demo_path = ? WHERE id = ?",
            (
                json.dumps(report, ensure_ascii=False),
                report.get("map"),
                demo_path,
                job_id,
            ),
        )


def get_job(job_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_report(job_id: str) -> dict | None:
    job = get_job(job_id)
    if not job or not job["report_json"]:
        return None
    return json.loads(job["report_json"])


def claim(job_id: str, profile_id: str, steamid: str) -> dict | None:
    report = get_report(job_id)
    if not report:
        return None
    player = report["reports"].get(steamid)
    if not player:
        return None
    with connect() as conn:
        conn.execute(
            "UPDATE jobs SET profile_id = ?, picked_steamid = ? WHERE id = ?",
            (profile_id, steamid, job_id),
        )
        conn.execute(
            """INSERT OR REPLACE INTO matches
               (job_id, profile_id, map, created_at, kills, deaths, adr, rating, won)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                job_id,
                profile_id,
                report["map"],
                time.time(),
                player["kills"],
                player["deaths"],
                player["adr"],
                player["rating"],
                _won(report, steamid),
            ),
        )
    return player


def _won(report: dict, steamid: str) -> int | None:
    rounds = report["reports"][steamid]["rounds"]
    decided = [r for r in rounds if r["won"] is not None]
    if not decided:
        return None
    return int(sum(1 for r in decided if r["won"]) > len(decided) / 2)


def profile_matches(profile_id: str, limit: int = 50) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM matches WHERE profile_id = ? ORDER BY created_at DESC LIMIT ?",
            (profile_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def cleanup(now: float | None = None) -> int:
    """Удаляет отчёты и файлы старше суток."""
    now = now or time.time()
    edge = now - TTL_SECONDS
    removed = 0
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, demo_path FROM jobs WHERE created_at < ? AND status != 'expired'",
            (edge,),
        ).fetchall()
        for row in rows:
            if row["demo_path"]:
                Path(row["demo_path"]).unlink(missing_ok=True)
            conn.execute(
                "DELETE FROM jobs WHERE id = ?", (row["id"],)
            )
            conn.execute("DELETE FROM matches WHERE job_id = ?", (row["id"],))
            removed += 1
    return removed
