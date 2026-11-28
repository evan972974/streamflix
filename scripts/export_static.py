#!/usr/bin/env python3
"""Export catalog and link status to docs/data/ for GitHub Pages."""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, scraper  # noqa: E402

DOCS_DATA = ROOT / "docs" / "data"
CONFIG_PATH = ROOT / "config.json"


async def main() -> None:
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    db.init_db()

    if CONFIG_PATH.exists():
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        updates = {}
        if cfg.get("source_base_url"):
            updates["source_base_url"] = cfg["source_base_url"].rstrip("/")
        if "series_source_url" in cfg:
            updates["series_source_url"] = cfg["series_source_url"].strip()
        if updates:
            db.update_settings(updates)

    webhook_env = os.environ.get("WEBHOOK_URL", "").strip()
    if webhook_env:
        db.update_settings({"webhook_url": webhook_env})

    # Load previous status from docs/data/status.json if present (for stateless CI runs)
    status_file = DOCS_DATA / "status.json"
    prev_token = ""
    if status_file.exists():
        try:
            prev_data = json.loads(status_file.read_text(encoding="utf-8"))
            prev_token = prev_data.get("current_token", "")
            if prev_token:
                db.update_settings({"current_token": prev_token})
        except Exception:
            pass

    max_details = 150
    if CONFIG_PATH.exists():
        try:
            max_details = int(json.loads(CONFIG_PATH.read_text(encoding="utf-8")).get("max_details", 150))
        except Exception:
            pass

    res = await scraper.sync_catalog(max_details=max_details, include_categories=True)
    print("Sync result:", res)

    settings = db.get_settings()
    movies = db.get_movies("movie")
    categories = sorted({m["category"] for m in movies if m.get("category")})
    trending = [m for m in movies if m.get("is_trending")][:20]
    notifications = db.get_notifications(limit=25)

    catalog_payload = {
        "total": len(movies),
        "trending": trending,
        "categories": categories,
        "movies": movies,
    }
    status_payload = {
        "source_base_url": settings["source_base_url"],
        "current_token": settings["current_token"],
        "series_source_url": settings.get("series_source_url", ""),
        "last_checked_at": settings.get("last_checked_at", ""),
        "last_sync_at": settings.get("last_sync_at", ""),
        "last_status": settings.get("last_status", "ok"),
        "notifications": notifications,
    }

    (DOCS_DATA / "catalog.json").write_text(
        json.dumps(catalog_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    status_file.write_text(
        json.dumps(status_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(movies)} movies to {DOCS_DATA}")


if __name__ == "__main__":
    asyncio.run(main())
