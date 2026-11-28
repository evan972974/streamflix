import asyncio
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app import db

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}

sync_state: Dict[str, Any] = {
    "running": False,
    "stage": "idle",
    "processed": 0,
    "total": 0,
    "last_error": "",
}


async def send_webhook(webhook_url: str, title: str, message: str) -> bool:
    url = (webhook_url or "").strip()
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            if "ntfy.sh" in url:
                await client.post(
                    url,
                    content=message.encode("utf-8"),
                    headers={"Title": title},
                )
            else:
                # Compatible with Discord, Slack, and generic JSON webhooks
                payload = {
                    "text": f"**{title}**\n{message}",
                    "content": f"**{title}**\n{message}",
                    "title": title,
                    "message": message,
                }
                await client.post(url, json=payload)
        return True
    except Exception:
        return False


def _extract_token_from_root_html(html: str) -> Optional[str]:
    soup = BeautifulSoup(html, "html.parser")
    # Primary: <a aria-label="Entrer sur farwov" href="b9e6036">
    enter_link = soup.find("a", attrs={"aria-label": re.compile(r"entrer", re.I)})
    if enter_link and enter_link.get("href"):
        href = enter_link["href"].strip().strip("/")
        token = href.split("/")[0]
        if re.fullmatch(r"[a-zA-Z0-9_-]{4,24}", token):
            return token

    # Fallback: any link matching /<token>/home/
    for a in soup.find_all("a", href=True):
        m = re.search(r"/([a-zA-Z0-9_-]{4,24})/home/", a["href"])
        if m:
            return m.group(1)
    return None


async def check_and_update_token() -> Dict[str, Any]:
    settings = db.get_settings()
    base_url = settings["source_base_url"].rstrip("/")
    old_token = settings["current_token"]
    now = db.utc_now_iso()

    try:
        async with httpx.AsyncClient(
            headers=HEADERS, follow_redirects=True, timeout=15.0
        ) as client:
            resp = await client.get(base_url + "/")
            resp.raise_for_status()
            final_parsed = urlparse(str(resp.url))
            final_base = f"{final_parsed.scheme}://{final_parsed.netloc}"
            new_token = _extract_token_from_root_html(resp.text)

        if not new_token:
            db.update_settings({"last_checked_at": now, "last_status": "token_not_found"})
            msg = (
                f"Impossible de trouver le jeton quotidien sur {base_url}. "
                "Vérifiez si l'adresse du site a changé."
            )
            db.add_notification(
                "domain_error",
                "Vérification du lien requise",
                msg,
                old_value=f"{base_url}/{old_token}",
                new_value="",
            )
            await send_webhook(settings.get("webhook_url", ""), "StreamFlix - Alerte Lien", msg)
            return {
                "ok": False,
                "changed": False,
                "base_url": base_url,
                "token": old_token,
                "error": "Jeton introuvable sur la page d'accueil.",
            }

        domain_changed = final_base != base_url
        token_changed = new_token != old_token

        db.update_settings(
            {
                "source_base_url": final_base,
                "current_token": new_token,
                "last_checked_at": now,
                "last_status": "ok",
            }
        )

        if domain_changed or token_changed:
            old_full = f"{base_url}/{old_token}/home/farwov"
            new_full = f"{final_base}/{new_token}/home/farwov"
            msg = (
                f"Le lien du site source a changé automatiquement : "
                f"{old_full} → {new_full}. Vous pouvez vérifier ou modifier l'adresse dans Paramètres."
            )
            db.add_notification(
                "link_changed",
                "Nouveau lien détecté !",
                msg,
                old_value=old_full,
                new_value=new_full,
            )
            await send_webhook(
                settings.get("webhook_url", ""),
                "StreamFlix - Nouveau lien détecté",
                msg,
            )

        return {
            "ok": True,
            "changed": domain_changed or token_changed,
            "base_url": final_base,
            "token": new_token,
            "old_token": old_token,
        }
    except Exception as exc:
        db.update_settings({"last_checked_at": now, "last_status": "error"})
        msg = (
            f"Erreur lors de l'accès à {base_url} ({exc}). "
            "Le site a peut-être changé de domaine : vérifiez ou saisissez la nouvelle adresse."
        )
        db.add_notification(
            "domain_error",
            "Site source inaccessible",
            msg,
            old_value=f"{base_url}/{old_token}",
            new_value="",
        )
        await send_webhook(settings.get("webhook_url", ""), "StreamFlix - Site inaccessible", msg)
        return {
            "ok": False,
            "changed": False,
            "base_url": base_url,
            "token": old_token,
            "error": str(exc),
        }


def _upgrade_tmdb_poster(url: str, size: str = "w780") -> str:
    if "image.tmdb.org/t/p/" in url:
        return re.sub(r"/t/p/w\d+/", f"/t/p/{size}/", url)
    return url


def _parse_cards_from_html(html: str, default_cat: str = "À l'affiche") -> Tuple[List[Dict[str, Any]], List[Tuple[str, str]]]:
    soup = BeautifulSoup(html, "html.parser")
    movies: Dict[str, Dict[str, Any]] = {}
    categories: Dict[str, str] = {}

    # Collect category links
    for a in soup.find_all("a", href=re.compile(r"/c/farwov/\d+")):
        href = a.get("href", "")
        m = re.search(r"/c/farwov/(\d+)", href)
        if m:
            cat_id = m.group(1)
            cat_name = a.get_text(" ", strip=True)
            if cat_name and cat_id not in categories:
                categories[cat_id] = cat_name

    # Collect movie cards (trend-card, film-card, showcase-card)
    for card in soup.select("a.trend-card, a.film-card, a.showcase-card"):
        href = card.get("href", "")
        m = re.search(r"/b/farwov/(\d+)", href)
        if not m:
            continue
        movie_id = m.group(1)
        is_trending = "trend-card" in (card.get("class") or [])

        img = card.find("img")
        poster_url = img.get("src", "").strip() if img else ""
        title_el = card.select_one(".trend-card-title, .film-card-title")
        title = title_el.get_text(strip=True) if title_el else (img.get("alt", "").strip() if img else "")

        year_el = card.select_one(".trend-card-date")
        year = year_el.get_text(strip=True) if year_el else ""

        cat_el = card.select_one(".trend-card-cat")
        cat_text = cat_el.get_text(" ", strip=True) if cat_el else ""
        # Format is often "2026 · Drame"
        category = default_cat
        if "·" in cat_text:
            parts = [p.strip() for p in cat_text.split("·") if p.strip()]
            if len(parts) >= 2:
                category = parts[-1]
        elif cat_text and cat_text != year:
            category = cat_text

        existing = movies.get(movie_id)
        if existing:
            existing["is_trending"] = existing["is_trending"] or is_trending
            if category != default_cat and existing["category"] == default_cat:
                existing["category"] = category
        else:
            movies[movie_id] = {
                "id": movie_id,
                "title": title or f"Film #{movie_id}",
                "year": year,
                "category": category,
                "poster_url": poster_url,
                "backdrop_url": _upgrade_tmdb_poster(poster_url, "w780"),
                "source_path": href,
                "is_trending": is_trending,
                "media_type": "movie",
            }

    return list(movies.values()), list(categories.items())


async def fetch_movie_detail(
    client: httpx.AsyncClient, base_url: str, token: str, movie_id: str
) -> Optional[Dict[str, Any]]:
    url = f"{base_url}/{token}/b/farwov/{movie_id}"
    try:
        resp = await client.get(url)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")

        iframe = soup.select_one("#film-player iframe")
        iframe_url = iframe.get("src", "").strip() if iframe else ""

        synopsis_el = soup.select_one("#film-synopsis-text")
        synopsis = synopsis_el.get_text(" ", strip=True) if synopsis_el else ""

        cat_el = soup.select_one(".film-detail-cat")
        category = cat_el.get_text(strip=True) if cat_el else ""
        category_id = ""
        if cat_el and cat_el.get("href"):
            m = re.search(r"/c/farwov/(\d+)", cat_el["href"])
            if m:
                category_id = m.group(1)

        title_el = soup.select_one(".film-detail-title")
        raw_title = title_el.get_text(" ", strip=True) if title_el else ""
        year = ""
        title = raw_title
        ym = re.search(r"\((\d{4})\)\s*$", raw_title)
        if ym:
            year = ym.group(1)
            title = raw_title[: ym.start()].strip()

        poster_el = soup.select_one(".film-detail-poster img")
        poster_url = poster_el.get("src", "").strip() if poster_el else ""

        return {
            "id": str(movie_id),
            "title": title,
            "year": year,
            "category": category,
            "category_id": category_id,
            "poster_url": poster_url,
            "backdrop_url": _upgrade_tmdb_poster(poster_url, "w780") if poster_url else "",
            "synopsis": synopsis,
            "iframe_url": iframe_url,
            "source_path": f"/{token}/b/farwov/{movie_id}",
        }
    except Exception:
        return None


async def sync_catalog(max_details: int = 80, include_categories: bool = True) -> Dict[str, Any]:
    if sync_state["running"]:
        return {"ok": False, "message": "Une synchronisation est déjà en cours."}

    sync_state.update({"running": True, "stage": "check_link", "processed": 0, "total": 0, "last_error": ""})
    try:
        link_res = await check_and_update_token()
        if not link_res.get("ok"):
            sync_state.update({"running": False, "stage": "error", "last_error": link_res.get("error", "")})
            return {"ok": False, "message": link_res.get("error", "Lien invalide")}

        base_url = link_res["base_url"]
        token = link_res["token"]

        sync_state["stage"] = "scraping_home"
        async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=15.0) as client:
            home_url = f"{base_url}/{token}/home/farwov"
            resp = await client.get(home_url)
            resp.raise_for_status()
            home_movies, categories = _parse_cards_from_html(resp.text)

            all_movies: Dict[str, Dict[str, Any]] = {m["id"]: m for m in home_movies}

            if include_categories and categories:
                sync_state["stage"] = "scraping_categories"
                for cat_id, cat_name in categories[:10]:
                    try:
                        cat_resp = await client.get(f"{base_url}/{token}/c/farwov/{cat_id}/0")
                        if cat_resp.status_code == 200:
                            cat_movies, _ = _parse_cards_from_html(cat_resp.text, default_cat=cat_name)
                            for cm in cat_movies:
                                cm["category_id"] = cat_id
                                if cm["id"] not in all_movies:
                                    all_movies[cm["id"]] = cm
                                elif all_movies[cm["id"]]["category"] == "À l'affiche":
                                    all_movies[cm["id"]]["category"] = cat_name
                    except Exception:
                        continue

            for m in all_movies.values():
                db.upsert_movie(m)

            # Fetch details (iframe + synopsis) for items missing them
            missing = db.get_movies_missing_details()[:max_details]
            sync_state["stage"] = "fetching_videos"
            sync_state["total"] = len(missing)

            sem = asyncio.Semaphore(5)

            async def _worker(item: Dict[str, Any]) -> None:
                async with sem:
                    detail = await fetch_movie_detail(client, base_url, token, item["id"])
                    if detail:
                        detail["is_trending"] = item.get("is_trending", 0)
                        db.upsert_movie(detail)
                    sync_state["processed"] += 1

            await asyncio.gather(*[_worker(m) for m in missing])

        now = db.utc_now_iso()
        db.update_settings({"last_sync_at": now, "last_status": "ok"})
        sync_state.update({"running": False, "stage": "done"})
        return {
            "ok": True,
            "discovered": len(all_movies),
            "details_fetched": sync_state["processed"],
        }
    except Exception as exc:
        sync_state.update({"running": False, "stage": "error", "last_error": str(exc)})
        return {"ok": False, "message": str(exc)}
