#!/usr/bin/env python3
"""Export movies, animes/mangas, and link status to docs/data/ for GitHub Pages."""
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, scraper  # noqa: E402

DOCS_DATA = ROOT / "docs" / "data"
CONFIG_PATH = ROOT / "config.json"


async def fetch_anime_sama_catalogue(base_url: str = "https://anime-sama.to") -> list:
    items = []
    try:
        async with httpx.AsyncClient(
            headers=scraper.HEADERS, follow_redirects=True, timeout=15.0
        ) as client:
            resp = await client.get(f"{base_url.rstrip('/')}/catalogue/")
            if resp.status_code != 200:
                return items
            soup = BeautifulSoup(resp.text, "html.parser")
            for card in soup.select("div.as-carte.as-carte-oeuvre"):
                link_el = card.select_one("a.as-carte-lien")
                href = link_el.get("href", "").strip() if link_el else ""
                title = card.get("data-nom", "").strip()
                if not title:
                    t_el = card.select_one(".as-carte-titre")
                    title = t_el.get_text(strip=True) if t_el else ""
                img = card.get("data-img", "").strip()
                if not img:
                    img_el = card.select_one(".as-carte-image img")
                    img = img_el.get("src", "").strip() if img_el else ""

                badges = [b.get_text(strip=True) for b in card.select(".as-badge")]
                langs = [
                    im.get("alt", "").strip()
                    for im in card.select(".as-drapeau img")
                    if im.get("alt")
                ]
                kind = "Manga / Webtoon" if any(
                    k in ("Manga", "Webtoon", "Scans") for k in badges
                ) else "Anime"
                if "Anime" in badges and any(k in ("Webtoon", "Manga") for k in badges):
                    kind = "Anime & Manga"

                if href and title:
                    items.append(
                        {
                            "id": href.rstrip("/").split("/")[-1],
                            "title": title,
                            "poster_url": img,
                            "url": href if href.startswith("http") else f"{base_url.rstrip('/')}{href}",
                            "kind": kind,
                            "badges": badges,
                            "langs": langs,
                        }
                    )
    except Exception as exc:
        print("Anime-Sama catalogue error:", exc)
    return items


async def main() -> None:
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    db.init_db()

    anime_url = "https://anime-sama.to"
    if CONFIG_PATH.exists():
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        updates = {}
        if cfg.get("source_base_url"):
            updates["source_base_url"] = cfg["source_base_url"].rstrip("/")
        if "series_source_url" in cfg:
            updates["series_source_url"] = cfg["series_source_url"].strip()
        if cfg.get("anime_source_url"):
            anime_url = cfg["anime_source_url"].rstrip("/")
        if updates:
            db.update_settings(updates)

    webhook_env = os.environ.get("WEBHOOK_URL", "").strip()
    if webhook_env:
        db.update_settings({"webhook_url": webhook_env})

    catalog_file = DOCS_DATA / "catalog.json"
    prev_ids = set()
    if catalog_file.exists():
        try:
            prev_cat = json.loads(catalog_file.read_text(encoding="utf-8"))
            prev_ids = {str(m["id"]) for m in prev_cat.get("movies", [])}
        except Exception:
            pass

    status_file = DOCS_DATA / "status.json"
    if status_file.exists():
        try:
            prev_data = json.loads(status_file.read_text(encoding="utf-8"))
            prev_token = prev_data.get("current_token", "")
            if prev_token:
                db.update_settings({"current_token": prev_token})
        except Exception:
            pass

    max_details = 300
    if CONFIG_PATH.exists():
        try:
            max_details = int(json.loads(CONFIG_PATH.read_text(encoding="utf-8")).get("max_details", 300))
        except Exception:
            pass

    res = await scraper.sync_catalog(max_details=max_details, include_categories=True)
    print("Sync result:", res)

    settings = db.get_settings()
    movies = db.get_movies("movie")
    for m in movies:
        if m.get("iframe_url") and not m.get("players"):
            m["players"] = [{"name": "Lecteur 1", "url": m["iframe_url"]}]

    categories = sorted({m["category"] for m in movies if m.get("category")})
    trending = [m for m in movies if m.get("is_trending")][:20]

    new_movies = [m for m in movies if prev_ids and str(m["id"]) not in prev_ids]
    new_today_ids = [str(m["id"]) for m in new_movies]

    if new_movies:
        sample_titles = ", ".join(m["title"] for m in new_movies[:5])
        more = f" (+{len(new_movies) - 5} autres)" if len(new_movies) > 5 else ""
        msg = f"{len(new_movies)} nouveau(x) film(s) ajouté(s) : {sample_titles}{more}"
        db.add_notification("sync_done", "Nouveautés du jour", msg)
        await scraper.send_webhook(
            settings.get("webhook_url", ""),
            "StreamFlix - Nouveautés du jour",
            msg,
        )

    animes = await fetch_anime_sama_catalogue(anime_url)
    animes_file = DOCS_DATA / "animes.json"
    animes_file.write_text(
        json.dumps({"total": len(animes), "source_url": anime_url, "items": animes}, ensure_ascii=False),
        encoding="utf-8",
    )

    notifications = db.get_notifications(limit=25)

    catalog_payload = {
        "total": len(movies),
        "new_today": new_today_ids,
        "trending": trending,
        "categories": categories,
        "movies": movies,
    }
    status_payload = {
        "source_base_url": settings["source_base_url"],
        "current_token": settings["current_token"],
        "series_source_url": settings.get("series_source_url", ""),
        "anime_source_url": anime_url,
        "last_checked_at": settings.get("last_checked_at", ""),
        "last_sync_at": settings.get("last_sync_at", ""),
        "last_status": settings.get("last_status", "ok"),
        "notifications": notifications,
    }

    catalog_file.write_text(
        json.dumps(catalog_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    status_file.write_text(
        json.dumps(status_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(movies)} movies & {len(animes)} animes/mangas to {DOCS_DATA}")


if __name__ == "__main__":
    asyncio.run(main())
