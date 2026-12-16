import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row

from app.config import settings
from app.schemas.analysis import VideoAnalysisResult


def _use_postgres() -> bool:
    return bool(settings.database_url and settings.database_url.strip())


def _get_sqlite_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(settings.db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _get_pg_conn() -> psycopg.Connection:
    # prepare_threshold=None ensures compatibility with Supabase transaction/session poolers
    return psycopg.connect(
        settings.database_url.strip(),
        row_factory=dict_row,
        prepare_threshold=None,
    )


def init_db() -> None:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS videos (
                        id SERIAL PRIMARY KEY,
                        video_id TEXT UNIQUE,
                        platform TEXT NOT NULL DEFAULT 'youtube',
                        original_url TEXT,
                        title TEXT NOT NULL,
                        channel_name TEXT,
                        thumbnail_url TEXT,
                        analysis_source TEXT NOT NULL,
                        short_summary TEXT NOT NULL,
                        analysis_json TEXT NOT NULL,
                        searchable_text TEXT NOT NULL,
                        embedding_json TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        next_resurface_at TEXT,
                        resurface_stage INTEGER NOT NULL DEFAULT 0,
                        resurface_status TEXT NOT NULL DEFAULT 'active',
                        last_resurfaced_at TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE videos
                      ADD COLUMN IF NOT EXISTS next_resurface_at TEXT,
                      ADD COLUMN IF NOT EXISTS resurface_stage INTEGER NOT NULL DEFAULT 0,
                      ADD COLUMN IF NOT EXISTS resurface_status TEXT NOT NULL DEFAULT 'active',
                      ADD COLUMN IF NOT EXISTS last_resurfaced_at TEXT
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS weekly_digests (
                        id SERIAL PRIMARY KEY,
                        week_start TEXT NOT NULL,
                        week_end TEXT NOT NULL,
                        item_count INTEGER NOT NULL,
                        summary TEXT NOT NULL,
                        connections_json TEXT NOT NULL,
                        video_ids_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS push_subscriptions (
                        id SERIAL PRIMARY KEY,
                        endpoint TEXT UNIQUE NOT NULL,
                        p256dh TEXT NOT NULL,
                        auth TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
            conn.commit()
        return

    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    with _get_sqlite_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT UNIQUE,
                platform TEXT NOT NULL DEFAULT 'youtube',
                original_url TEXT,
                title TEXT NOT NULL,
                channel_name TEXT,
                thumbnail_url TEXT,
                analysis_source TEXT NOT NULL,
                short_summary TEXT NOT NULL,
                analysis_json TEXT NOT NULL,
                searchable_text TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                next_resurface_at TEXT,
                resurface_stage INTEGER NOT NULL DEFAULT 0,
                resurface_status TEXT NOT NULL DEFAULT 'active',
                last_resurfaced_at TEXT
            )
            """
        )
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(videos)").fetchall()
        }
        if "platform" not in cols:
            conn.execute(
                "ALTER TABLE videos ADD COLUMN platform TEXT NOT NULL DEFAULT 'youtube'"
            )
        if "next_resurface_at" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN next_resurface_at TEXT")
        if "resurface_stage" not in cols:
            conn.execute(
                "ALTER TABLE videos ADD COLUMN resurface_stage INTEGER NOT NULL DEFAULT 0"
            )
        if "resurface_status" not in cols:
            conn.execute(
                "ALTER TABLE videos ADD COLUMN resurface_status TEXT NOT NULL DEFAULT 'active'"
            )
        if "last_resurfaced_at" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN last_resurfaced_at TEXT")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS weekly_digests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week_start TEXT NOT NULL,
                week_end TEXT NOT NULL,
                item_count INTEGER NOT NULL,
                summary TEXT NOT NULL,
                connections_json TEXT NOT NULL,
                video_ids_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT UNIQUE NOT NULL,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _write_compact_text_note(
    note_key: str,
    result: VideoAnalysisResult,
    created_at: str,
) -> Optional[Path]:
    """Write a small, human-readable text summary file on local disk (skipped on Vercel)."""
    if settings.is_vercel:
        return None
    lines = [
        f"Title: {result.title}",
        f"Channel: {result.channel_name or 'Unknown'}",
        f"URL: {result.original_url or 'Local upload'}",
        f"Saved: {created_at}",
        "",
        "SHORT SUMMARY:",
        result.short_summary,
        "",
        "MAIN IDEAS:",
        *[f"- {idea}" for idea in result.main_ideas],
        "",
        "IMPORTANT CONCEPTS:",
        ", ".join(result.important_concepts),
        "",
        "VISUAL DESCRIPTION:",
        result.visual_description,
        "",
        "TIMESTAMPS:",
        *[f"- [{ts.timestamp}] {ts.description}" for ts in result.useful_timestamps],
        "",
        "TAGS:",
        ", ".join(result.searchable_tags),
    ]
    if result.raw_imported_text:
        lines.extend(["", "ORIGINAL IMPORTED TEXT:", result.raw_imported_text])
    note_path = settings.notes_dir / f"{note_key}.txt"
    note_path.write_text("\n".join(lines), encoding="utf-8")
    return note_path


def _row_to_summary(row: Any) -> Dict[str, Any]:
    analysis = json.loads(row["analysis_json"])
    platform = row["platform"] if "platform" in row.keys() else "youtube"
    return {
        "id": row["id"],
        "video_id": row["video_id"],
        "platform": platform,
        "original_url": row["original_url"],
        "title": row["title"],
        "channel_name": row["channel_name"],
        "thumbnail_url": row["thumbnail_url"],
        "analysis_source": row["analysis_source"],
        "short_summary": row["short_summary"],
        "searchable_tags": analysis.get("searchable_tags", []),
        "created_at": row["created_at"],
    }


def _row_to_detail(row: Any) -> Dict[str, Any]:
    analysis = json.loads(row["analysis_json"])
    analysis["id"] = row["id"]
    analysis["platform"] = (
        row["platform"] if "platform" in row.keys() else analysis.get("platform", "youtube")
    )
    analysis["created_at"] = row["created_at"]
    return analysis


def get_video_by_video_id(video_id: str) -> Optional[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM videos WHERE video_id = %s", (video_id,))
                row = cur.fetchone()
        return _row_to_detail(row) if row else None

    with _get_sqlite_conn() as conn:
        row = conn.execute(
            "SELECT * FROM videos WHERE video_id = ?", (video_id,)
        ).fetchone()
    return _row_to_detail(row) if row else None


def get_video_by_id(row_id: int) -> Optional[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM videos WHERE id = %s", (row_id,))
                row = cur.fetchone()
        return _row_to_detail(row) if row else None

    with _get_sqlite_conn() as conn:
        row = conn.execute("SELECT * FROM videos WHERE id = ?", (row_id,)).fetchone()
    return _row_to_detail(row) if row else None


def list_videos(limit: int = 100, tag_or_text: Optional[str] = None) -> List[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                if tag_or_text and tag_or_text.strip():
                    pattern = f"%{tag_or_text.strip()}%"
                    cur.execute(
                        """
                        SELECT * FROM videos
                        WHERE title ILIKE %s OR channel_name ILIKE %s OR searchable_text ILIKE %s
                        ORDER BY id DESC LIMIT %s
                        """,
                        (pattern, pattern, pattern, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM videos ORDER BY id DESC LIMIT %s", (limit,)
                    )
                rows = cur.fetchall()
        return [_row_to_summary(r) for r in rows]

    with _get_sqlite_conn() as conn:
        if tag_or_text and tag_or_text.strip():
            pattern = f"%{tag_or_text.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM videos
                WHERE title LIKE ? OR channel_name LIKE ? OR searchable_text LIKE ?
                ORDER BY id DESC LIMIT ?
                """,
                (pattern, pattern, pattern, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM videos ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [_row_to_summary(r) for r in rows]


def save_video(
    result: VideoAnalysisResult,
    searchable_text: str,
    embedding: List[float],
) -> Dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    next_resurface = (now_dt + timedelta(days=1)).isoformat()
    analysis_json = result.model_dump_json()
    embedding_json = json.dumps(embedding)

    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO videos (
                        video_id, platform, original_url, title, channel_name, thumbnail_url,
                        analysis_source, short_summary, analysis_json,
                        searchable_text, embedding_json, created_at,
                        next_resurface_at, resurface_stage, resurface_status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        result.video_id,
                        result.platform,
                        result.original_url,
                        result.title,
                        result.channel_name,
                        result.thumbnail_url,
                        result.analysis_source,
                        result.short_summary,
                        analysis_json,
                        searchable_text,
                        embedding_json,
                        now,
                        next_resurface,
                        0,
                        "active",
                    ),
                )
                row_id = cur.fetchone()["id"]
            conn.commit()
    else:
        with _get_sqlite_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO videos (
                    video_id, platform, original_url, title, channel_name, thumbnail_url,
                    analysis_source, short_summary, analysis_json,
                    searchable_text, embedding_json, created_at,
                    next_resurface_at, resurface_stage, resurface_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.video_id,
                    result.platform,
                    result.original_url,
                    result.title,
                    result.channel_name,
                    result.thumbnail_url,
                    result.analysis_source,
                    result.short_summary,
                    analysis_json,
                    searchable_text,
                    embedding_json,
                    now,
                    next_resurface,
                    0,
                    "active",
                ),
            )
            conn.commit()
            row_id = cursor.lastrowid

    note_key = result.video_id or f"upload_{row_id}"
    _write_compact_text_note(note_key, result, now)

    saved = get_video_by_id(row_id)
    assert saved is not None
    return saved


def delete_video(row_id: int) -> bool:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM videos WHERE id = %s RETURNING id", (row_id,))
                deleted_row = cur.fetchone()
            conn.commit()
        return deleted_row is not None

    with _get_sqlite_conn() as conn:
        row = conn.execute("SELECT video_id FROM videos WHERE id = ?", (row_id,)).fetchone()
        if not row:
            return False
        conn.execute("DELETE FROM videos WHERE id = ?", (row_id,))
        conn.commit()

    note_key = row["video_id"] or f"upload_{row_id}"
    note_path = settings.notes_dir / f"{note_key}.txt"
    if note_path.exists():
        try:
            note_path.unlink()
        except OSError:
            pass
    return True


def load_all_for_search() -> List[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, video_id, platform, original_url, title, channel_name, thumbnail_url,
                           short_summary, analysis_json, searchable_text, embedding_json, created_at
                    FROM videos
                    ORDER BY id DESC
                    """
                )
                rows = cur.fetchall()
    else:
        with _get_sqlite_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, video_id, platform, original_url, title, channel_name, thumbnail_url,
                       short_summary, analysis_json, searchable_text, embedding_json, created_at
                FROM videos
                ORDER BY id DESC
                """
            ).fetchall()

    items = []
    for r in rows:
        items.append(
            {
                "id": r["id"],
                "video_id": r["video_id"],
                "platform": r["platform"] if "platform" in r.keys() else "youtube",
                "original_url": r["original_url"],
                "title": r["title"],
                "channel_name": r["channel_name"],
                "thumbnail_url": r["thumbnail_url"],
                "short_summary": r["short_summary"],
                "analysis": json.loads(r["analysis_json"]),
                "searchable_text": r["searchable_text"],
                "embedding": json.loads(r["embedding_json"]),
                "created_at": r["created_at"],
            }
        )
    return items


def backfill_missing_resurface_dates(now_iso: str) -> int:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE videos
                    SET next_resurface_at = %s
                    WHERE next_resurface_at IS NULL AND resurface_status = 'active'
                    """,
                    (now_iso,),
                )
                updated = cur.rowcount
            conn.commit()
        return updated

    with _get_sqlite_conn() as conn:
        cur = conn.execute(
            """
            UPDATE videos
            SET next_resurface_at = ?
            WHERE next_resurface_at IS NULL AND resurface_status = 'active'
            """,
            (now_iso,),
        )
        conn.commit()
        return cur.rowcount


def get_due_resurface_videos(now_iso: str, limit: int = 3) -> List[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM videos
                    WHERE resurface_status = 'active'
                      AND (next_resurface_at IS NULL OR next_resurface_at <= %s)
                    ORDER BY COALESCE(next_resurface_at, created_at) ASC
                    LIMIT %s
                    """,
                    (now_iso, limit),
                )
                rows = cur.fetchall()
    else:
        with _get_sqlite_conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM videos
                WHERE resurface_status = 'active'
                  AND (next_resurface_at IS NULL OR next_resurface_at <= ?)
                ORDER BY COALESCE(next_resurface_at, created_at) ASC
                LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()

    items = []
    for r in rows:
        detail = _row_to_detail(r)
        detail["resurface_stage"] = r["resurface_stage"] if "resurface_stage" in r.keys() else 0
        detail["resurface_status"] = r["resurface_status"] if "resurface_status" in r.keys() else "active"
        detail["next_resurface_at"] = r["next_resurface_at"] if "next_resurface_at" in r.keys() else None
        items.append(detail)
    return items


def get_resurface_row(row_id: int) -> Optional[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, resurface_stage, resurface_status FROM videos WHERE id = %s",
                    (row_id,),
                )
                row = cur.fetchone()
        return dict(row) if row else None

    with _get_sqlite_conn() as conn:
        row = conn.execute(
            "SELECT id, resurface_stage, resurface_status FROM videos WHERE id = ?",
            (row_id,),
        ).fetchone()
    return dict(row) if row else None


def update_resurface_schedule(
    row_id: int,
    next_resurface_at: Optional[str],
    stage: int,
    status: str,
    last_resurfaced_at: str,
) -> None:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE videos
                    SET next_resurface_at = %s,
                        resurface_stage = %s,
                        resurface_status = %s,
                        last_resurfaced_at = %s
                    WHERE id = %s
                    """,
                    (next_resurface_at, stage, status, last_resurfaced_at, row_id),
                )
            conn.commit()
        return

    with _get_sqlite_conn() as conn:
        conn.execute(
            """
            UPDATE videos
            SET next_resurface_at = ?,
                resurface_stage = ?,
                resurface_status = ?,
                last_resurfaced_at = ?
            WHERE id = ?
            """,
            (next_resurface_at, stage, status, last_resurfaced_at, row_id),
        )
        conn.commit()


def load_videos_since(since_iso: str) -> List[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM videos WHERE created_at >= %s ORDER BY id DESC",
                    (since_iso,),
                )
                rows = cur.fetchall()
    else:
        with _get_sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM videos WHERE created_at >= ? ORDER BY id DESC",
                (since_iso,),
            ).fetchall()
    return [_row_to_detail(r) for r in rows]


def save_weekly_digest(
    week_start: str,
    week_end: str,
    item_count: int,
    summary: str,
    connections: List[str],
    video_ids: List[int],
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    connections_json = json.dumps(connections)
    video_ids_json = json.dumps(video_ids)

    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO weekly_digests (
                        week_start, week_end, item_count, summary,
                        connections_json, video_ids_json, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (week_start, week_end, item_count, summary, connections_json, video_ids_json, now),
                )
                digest_id = cur.fetchone()["id"]
            conn.commit()
    else:
        with _get_sqlite_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO weekly_digests (
                    week_start, week_end, item_count, summary,
                    connections_json, video_ids_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (week_start, week_end, item_count, summary, connections_json, video_ids_json, now),
            )
            conn.commit()
            digest_id = cur.lastrowid

    return {
        "id": digest_id,
        "week_start": week_start,
        "week_end": week_end,
        "item_count": item_count,
        "summary": summary,
        "connections": connections,
        "video_ids": video_ids,
        "created_at": now,
    }


def get_latest_weekly_digest() -> Optional[Dict[str, Any]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM weekly_digests ORDER BY id DESC LIMIT 1")
                row = cur.fetchone()
    else:
        with _get_sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM weekly_digests ORDER BY id DESC LIMIT 1"
            ).fetchone()

    if not row:
        return None
    return {
        "id": row["id"],
        "week_start": row["week_start"],
        "week_end": row["week_end"],
        "item_count": row["item_count"],
        "summary": row["summary"],
        "connections": json.loads(row["connections_json"]),
        "video_ids": json.loads(row["video_ids_json"]),
        "created_at": row["created_at"],
    }


def save_push_subscription(endpoint: str, p256dh: str, auth: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO push_subscriptions (endpoint, p256dh, auth, created_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (endpoint) DO UPDATE
                    SET p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth
                    """,
                    (endpoint, p256dh, auth, now),
                )
            conn.commit()
        return

    with _get_sqlite_conn() as conn:
        conn.execute(
            """
            INSERT INTO push_subscriptions (endpoint, p256dh, auth, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth
            """,
            (endpoint, p256dh, auth, now),
        )
        conn.commit()


def delete_push_subscription(endpoint: str) -> None:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM push_subscriptions WHERE endpoint = %s", (endpoint,))
            conn.commit()
        return

    with _get_sqlite_conn() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
        conn.commit()


def list_push_subscriptions() -> List[Dict[str, str]]:
    if _use_postgres():
        with _get_pg_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT endpoint, p256dh, auth FROM push_subscriptions")
                rows = cur.fetchall()
        return [dict(r) for r in rows]

    with _get_sqlite_conn() as conn:
        rows = conn.execute("SELECT endpoint, p256dh, auth FROM push_subscriptions").fetchall()
    return [dict(r) for r in rows]
