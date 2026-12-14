"""Демолаб — разбор демок CS2."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, jobs

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
MAX_BYTES = 500 * 1024 * 1024
RATE_LIMIT = 3
RATE_WINDOW = 60 * 60

app = FastAPI(title="Демолаб")
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _fmt_date(ts: float) -> str:
    return time.strftime("%d.%m %H:%M", time.localtime(ts))


def _fmt_weapons(weapons: dict) -> str:
    ordered = sorted(weapons.items(), key=lambda kv: -kv[1])[:3]
    return ", ".join(f"{name} ×{count}" for name, count in ordered)


templates.env.filters["datetime"] = _fmt_date
templates.env.filters["weapons"] = _fmt_weapons

_hits: dict[str, list[float]] = {}


def _cleanup_loop() -> None:
    """Раз в час убирает отчёты старше суток и забытые файлы."""
    while True:
        time.sleep(60 * 60)
        try:
            db.cleanup()
        except Exception:  # noqa: BLE001 — уборка не должна ронять сервер
            pass


@app.on_event("startup")
def _startup() -> None:
    db.init()
    db.cleanup()
    jobs.start()
    threading.Thread(target=_cleanup_loop, name="demolab-cleanup", daemon=True).start()


def _profile(request: Request) -> str:
    return request.cookies.get("dl_profile") or str(uuid.uuid4())


def _check_rate(ip: str) -> None:
    now = time.time()
    stamps = [t for t in _hits.get(ip, []) if now - t < RATE_WINDOW]
    if len(stamps) >= RATE_LIMIT:
        raise HTTPException(429, "слишком много демок за час — попробуй позже")
    stamps.append(now)
    _hits[ip] = stamps


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    pid = _profile(request)
    response = templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"matches": db.profile_matches(pid)},
    )
    response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@app.get("/support", response_class=HTMLResponse)
def support(request: Request):
    return templates.TemplateResponse(request=request, name="support.html", context={})


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    ip = request.client.host if request.client else "unknown"
    _check_rate(ip)

    name = (file.filename or "demo.dem").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    lower = name.lower()
    if not (lower.endswith(".dem") or lower.endswith(".dem.zst")):
        raise HTTPException(400, "нужна демка CS2: файл .dem или .dem.zst")

    job_id = uuid.uuid4().hex[:12]
    db.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dst = db.UPLOAD_DIR / f"{job_id}{'.dem.zst' if lower.endswith('.zst') else '.dem'}"

    size = 0
    with open(dst, "wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                out.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, "демка больше 500 МБ — не влезет")
            out.write(chunk)

    if size < 1024:
        dst.unlink(missing_ok=True)
        raise HTTPException(400, "файл пустой")

    db.create_job(job_id, name, str(dst))
    jobs.enqueue(job_id, str(dst))
    return {"job": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "такого разбора нет или он уже удалён")
    report = json.loads(job["report_json"]) if job["report_json"] else None
    return {
        "status": job["status"],
        "error": job["error"],
        "map": job["map"],
        "players": (
            [{"steamid": p["steamid"], "name": p["name"]} for p in report["players"]]
            if report
            else None
        ),
    }


@app.post("/api/jobs/{job_id}/select")
async def select(job_id: str, request: Request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — мусор вместо JSON
        raise HTTPException(400, "нужен JSON вида {\"steamid\": \"...\"}")
    steamid = str(body.get("steamid", "")) if isinstance(body, dict) else ""
    pid = _profile(request)
    player = db.claim(job_id, pid, steamid)
    if not player:
        raise HTTPException(400, "такого игрока в этой демке нет")
    response = JSONResponse({"ok": True, "url": f"/m/{job_id}"})
    response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@app.get("/api/maps")
def maps():
    data = json.loads((ASSETS / "maps.json").read_text(encoding="utf-8"))
    return data


@app.get("/m/{job_id}", response_class=HTMLResponse)
def match_page(request: Request, job_id: str):
    job = db.get_job(job_id)
    if not job or not job["report_json"]:
        raise HTTPException(404, "отчёт не найден — он живёт сутки")

    report = json.loads(job["report_json"])
    pid = _profile(request)
    picked = job["picked_steamid"]

    if not picked:
        response = templates.TemplateResponse(
            request=request,
            name="choose.html",
            context={"job": job, "report": report},
        )
        response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
        return response

    player = report["reports"].get(picked)
    if not player:
        raise HTTPException(404, "игрок не найден в отчёте")

    response = templates.TemplateResponse(
        request=request,
        name="report.html",
        context={"job": job, "report": report, "player": player, "steamid": picked},
    )
    response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@app.get("/go")
def go_home():
    return RedirectResponse("/")
