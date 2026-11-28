import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import db, scraper

STATIC_DIR = Path(__file__).resolve().parent.parent / "docs"
scheduler = AsyncIOScheduler()


async def scheduled_daily_job() -> None:
    await scraper.sync_catalog(max_details=80, include_categories=True)


def reschedule_job(hours: int) -> None:
    hours = max(1, min(168, hours))
    if scheduler.get_job("daily_sync"):
        scheduler.reschedule_job("daily_sync", trigger="interval", hours=hours)
    else:
        scheduler.add_job(
            scheduled_daily_job,
            "interval",
            hours=hours,
            id="daily_sync",
            replace_existing=True,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    settings = db.get_settings()
    try:
        hours = int(settings.get("check_interval_hours", "24"))
    except ValueError:
        hours = 24

    scheduler.add_job(
        scheduled_daily_job,
        "interval",
        hours=max(1, hours),
        id="daily_sync",
        replace_existing=True,
    )
    scheduler.start()

    # Initial background sync if catalog is empty
    if not db.get_movies("movie"):
        asyncio.create_task(scraper.sync_catalog(max_details=40, include_categories=True))

    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="StreamFlix", lifespan=lifespan)


class SettingsUpdate(BaseModel):
    source_base_url: Optional[str] = None
    current_token: Optional[str] = None
    series_source_url: Optional[str] = None
    series_token: Optional[str] = None
    webhook_url: Optional[str] = None
    check_interval_hours: Optional[str] = None


class ReadNotifRequest(BaseModel):
    id: Optional[int] = None


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/catalog")
async def api_catalog(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
):
    movies = db.get_movies("movie", search=search, category=category)
    all_movies = db.get_movies("movie")
    categories = sorted({m["category"] for m in all_movies if m.get("category")})
    trending = [m for m in movies if m.get("is_trending")]
    return {
        "total": len(movies),
        "trending": trending[:20],
        "categories": categories,
        "movies": movies,
    }


@app.get("/api/movies/{movie_id}")
async def api_movie_detail(movie_id: str):
    movie = db.get_movie_by_id(movie_id)
    if not movie:
        raise HTTPException(status_code=404, detail="Vidéo introuvable")

    # Fetch iframe & synopsis on-demand if missing
    if not movie.get("iframe_url") or not movie.get("synopsis"):
        settings = db.get_settings()
        base_url = settings["source_base_url"].rstrip("/")
        token = settings["current_token"]
        async with httpx.AsyncClient(
            headers=scraper.HEADERS, follow_redirects=True, timeout=15.0
        ) as client:
            detail = await scraper.fetch_movie_detail(client, base_url, token, movie_id)
            if detail:
                detail["is_trending"] = movie.get("is_trending", 0)
                db.upsert_movie(detail)
                movie = db.get_movie_by_id(movie_id)

    # Similar movies in same category
    similar = [
        m
        for m in db.get_movies("movie", category=movie.get("category"))
        if m["id"] != movie["id"]
    ][:12]
    return {"movie": movie, "similar": similar}


@app.get("/api/series")
async def api_series():
    settings = db.get_settings()
    series_url = settings.get("series_source_url", "").strip()
    series_list = db.get_movies("series")
    return {
        "configured": bool(series_url),
        "series_source_url": series_url,
        "series": series_list,
    }


@app.get("/api/notifications")
async def api_notifications():
    items = db.get_notifications(limit=40)
    unread = sum(1 for n in items if not n["is_read"])
    return {"unread": unread, "notifications": items}


@app.post("/api/notifications/read")
async def api_notifications_read(body: ReadNotifRequest):
    db.mark_notifications_read(body.id)
    return {"ok": True}


@app.get("/api/settings")
async def api_get_settings():
    return {
        "settings": db.get_settings(),
        "sync_state": scraper.sync_state,
    }


@app.post("/api/settings")
async def api_update_settings(body: SettingsUpdate):
    updates: Dict[str, str] = {}
    for field in (
        "source_base_url",
        "current_token",
        "series_source_url",
        "series_token",
        "webhook_url",
        "check_interval_hours",
    ):
        val = getattr(body, field)
        if val is not None:
            cleaned = val.strip()
            if field == "source_base_url" and cleaned:
                cleaned = cleaned.rstrip("/")
            updates[field] = cleaned

    new_settings = db.update_settings(updates)
    if "check_interval_hours" in updates:
        try:
            reschedule_job(int(updates["check_interval_hours"]))
        except ValueError:
            pass

    return {"ok": True, "settings": new_settings}


@app.post("/api/sync/check-link")
async def api_check_link():
    res = await scraper.check_and_update_token()
    return res


@app.post("/api/sync/run")
async def api_run_sync(background_tasks: BackgroundTasks):
    if scraper.sync_state["running"]:
        return {"ok": False, "message": "Synchronisation déjà en cours."}
    background_tasks.add_task(scraper.sync_catalog, 80, True)
    return {"ok": True, "message": "Synchronisation lancée en arrière-plan."}


@app.get("/api/sync/status")
async def api_sync_status():
    return {
        "sync_state": scraper.sync_state,
        "settings": db.get_settings(),
    }


@app.post("/api/notifications/test-webhook")
async def api_test_webhook():
    settings = db.get_settings()
    url = settings.get("webhook_url", "").strip()
    if not url:
        return {"ok": False, "message": "Aucune URL de webhook configurée."}
    sent = await scraper.send_webhook(
        url,
        "StreamFlix - Test de notification",
        "Les alertes automatiques de changement de lien fonctionnent correctement !",
    )
    return {"ok": sent, "message": "Notification envoyée !" if sent else "Échec de l'envoi du webhook."}



app.mount("/", StaticFiles(directory=STATIC_DIR), name="docs")
