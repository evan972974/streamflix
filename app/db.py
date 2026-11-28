import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "streamflix.db"

DEFAULT_SETTINGS = {
    "source_base_url": "https://farwov.com",
    "current_token": "b9e6036",
    "series_source_url": "",
    "series_token": "",
    "webhook_url": "",
    "check_interval_hours": "24",
    "last_checked_at": "",
    "last_sync_at": "",
    "last_status": "idle",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS movies (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                year TEXT DEFAULT '',
                category TEXT DEFAULT 'Autre',
                category_id TEXT DEFAULT '',
                poster_url TEXT DEFAULT '',
                backdrop_url TEXT DEFAULT '',
                synopsis TEXT DEFAULT '',
                iframe_url TEXT DEFAULT '',
                source_path TEXT DEFAULT '',
                is_trending INTEGER DEFAULT 0,
                media_type TEXT DEFAULT 'movie',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                old_value TEXT DEFAULT '',
                new_value TEXT DEFAULT '',
                is_read INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        conn.commit()


def get_settings() -> Dict[str, str]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        result = dict(DEFAULT_SETTINGS)
        for row in rows:
            result[row["key"]] = row["value"]
        return result


def update_settings(updates: Dict[str, str]) -> Dict[str, str]:
    with get_conn() as conn:
        for key, value in updates.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
        conn.commit()
    return get_settings()


def upsert_movie(movie: Dict[str, Any]) -> None:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO movies (
                id, title, year, category, category_id, poster_url, backdrop_url,
                synopsis, iframe_url, source_path, is_trending, media_type,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = COALESCE(NULLIF(excluded.title, ''), movies.title),
                year = COALESCE(NULLIF(excluded.year, ''), movies.year),
                category = COALESCE(NULLIF(excluded.category, ''), movies.category),
                category_id = COALESCE(NULLIF(excluded.category_id, ''), movies.category_id),
                poster_url = COALESCE(NULLIF(excluded.poster_url, ''), movies.poster_url),
                backdrop_url = COALESCE(NULLIF(excluded.backdrop_url, ''), movies.backdrop_url),
                synopsis = COALESCE(NULLIF(excluded.synopsis, ''), movies.synopsis),
                iframe_url = COALESCE(NULLIF(excluded.iframe_url, ''), movies.iframe_url),
                source_path = COALESCE(NULLIF(excluded.source_path, ''), movies.source_path),
                is_trending = MAX(excluded.is_trending, movies.is_trending),
                media_type = COALESCE(NULLIF(excluded.media_type, ''), movies.media_type),
                updated_at = excluded.updated_at
            """,
            (
                str(movie["id"]),
                movie.get("title", "Sans titre"),
                movie.get("year", ""),
                movie.get("category", "Autre"),
                str(movie.get("category_id", "")),
                movie.get("poster_url", ""),
                movie.get("backdrop_url", ""),
                movie.get("synopsis", ""),
                movie.get("iframe_url", ""),
                movie.get("source_path", ""),
                1 if movie.get("is_trending") else 0,
                movie.get("media_type", "movie"),
                now,
                now,
            ),
        )
        conn.commit()


def get_movies(
    media_type: str = "movie",
    search: Optional[str] = None,
    category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    query = "SELECT * FROM movies WHERE media_type = ?"
    params: List[Any] = [media_type]
    if search:
        query += " AND (LOWER(title) LIKE ? OR LOWER(synopsis) LIKE ? OR LOWER(category) LIKE ?)"
        like = f"%{search.strip().lower()}%"
        params.extend([like, like, like])
    if category:
        query += " AND category = ?"
        params.append(category)
    query += " ORDER BY is_trending DESC, updated_at DESC, id DESC"
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_movie_by_id(movie_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM movies WHERE id = ?", (str(movie_id),)).fetchone()
        return dict(row) if row else None


def get_movies_missing_details() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM movies WHERE iframe_url = '' OR synopsis = '' ORDER BY is_trending DESC, updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def add_notification(
    notif_type: str,
    title: str,
    message: str,
    old_value: str = "",
    new_value: str = "",
) -> Dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO notifications (type, title, message, old_value, new_value, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (notif_type, title, message, old_value, new_value, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return dict(row)


def get_notifications(limit: int = 30) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def mark_notifications_read(notif_id: Optional[int] = None) -> None:
    with get_conn() as conn:
        if notif_id is not None:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
        else:
            conn.execute("UPDATE notifications SET is_read = 1")
        conn.commit()
