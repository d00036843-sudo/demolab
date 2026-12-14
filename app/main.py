"""Демолаб — разбор демок CS2."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, db, jobs

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
MAX_BYTES = 500 * 1024 * 1024
RATE_LIMIT = 3
RATE_WINDOW = 60 * 60

MAP_NAMES = {
    "de_mirage": "Mirage",
    "de_inferno": "Inferno",
    "de_dust2": "Dust II",
    "de_ancient": "Ancient",
    "de_anubis": "Anubis",
    "de_nuke": "Nuke",
    "de_vertigo": "Vertigo",
    "de_train": "Train",
    "de_overpass": "Overpass",
}

app = FastAPI(title="Демолаб")
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _fmt_date(ts: float) -> str:
    return time.strftime("%d.%m %H:%M", time.localtime(ts))


def _fmt_weapons(weapons: dict) -> str:
    ordered = sorted(weapons.items(), key=lambda kv: -kv[1])[:3]
    return ", ".join(f"{name} ×{count}" for name, count in ordered)


def _mapname(value: str) -> str:
    return MAP_NAMES.get(value, value.removeprefix("de_").capitalize())


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if 10 <= n % 100 <= 20:
        return many
    if n % 10 == 1:
        return one
    if 2 <= n % 10 <= 4:
        return few
    return many


def _server_name(value: str | None) -> str | None:
    if not value:
        return None
    low = value.lower()
    if "faceit" in low:
        return "FACEIT"
    if "valve" in low:
        return "Valve"
    if "esl" in low:
        return "ESL"
    return value[:42]


templates.env.filters["datetime"] = _fmt_date
templates.env.filters["weapons"] = _fmt_weapons
templates.env.filters["mapname"] = _mapname
templates.env.filters["server_name"] = _server_name
templates.env.filters["plural"] = _plural

PROS = json.loads((ASSETS / "pros.json").read_text(encoding="utf-8"))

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


@app.get("/search", response_class=HTMLResponse)
def search(request: Request, q: str = ""):
    q = q.strip()[:48]
    pid = _profile(request)
    matches = db.profile_matches(pid)
    pros: list[dict] = []

    if q:
        low = q.lower()
        pros = [
            p for p in PROS if low in p["nick"].lower() or low in p["real"].lower()
        ]
        matches = [
            m
            for m in matches
            if low in m["map"].lower() or low in _mapname(m["map"]).lower()
        ]
    else:
        pros = PROS[:8]

    response = templates.TemplateResponse(
        request=request,
        name="search.html",
        context={
            "q": q,
            "pros": pros,
            "matches": matches[:12],
            "hltv": (
                f"https://www.hltv.org/search?query={quote(q)}"
                if q
                else "https://www.hltv.org"
            ),
        },
    )
    response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@app.get("/support", response_class=HTMLResponse)
def support(request: Request):
    links = []
    if config.BOOSTY_URL:
        links.append(
            {
                "name": "Boosty",
                "url": config.BOOSTY_URL,
                "desc": "Разовый донат или подписка — как удобнее.",
            }
        )
    if config.DONATION_ALERTS_URL:
        links.append(
            {
                "name": "DonationAlerts",
                "url": config.DONATION_ALERTS_URL,
                "desc": "Донат с сообщением на экране.",
            }
        )
    return templates.TemplateResponse(
        request=request, name="support.html", context={"links": links}
    )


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

    table = sorted(
        report["reports"].values(),
        key=lambda p: (-p["rating"], p["name"].lower()),
    )

    response = templates.TemplateResponse(
        request=request,
        name="report.html",
        context={
            "job": job,
            "report": report,
            "player": player,
            "steamid": picked,
            "table": table,
            "me": picked,
        },
    )
    response.set_cookie("dl_profile", pid, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@app.get("/go")
def go_home():
    return RedirectResponse("/")
