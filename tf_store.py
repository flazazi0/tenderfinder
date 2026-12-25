"""Private, consented session data. Never put this database in the checkout."""

from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import sqlite3
import time

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError


LOCAL_DB = Path.home() / ".tenderfinder" / "analytics.sqlite3"
RETENTION = 30 * 86400
KINDS = {"visit", "region", "filter", "search", "download", "details", "open"}
SOURCES = {"cv", "gcf", "linkedin", "revera", "other", "direct"}
NOTICE = re.compile(r"https://www\.find-tender\.service\.gov\.uk/Notice/[0-9]+-[0-9]{4}")
SCHEMA = (Path(__file__).with_name("analytics.sql")).read_text(encoding="utf-8")


def setting(name, default=""):
    if name in os.environ:
        return os.environ[name]
    try:
        return st.secrets.get(name, default)
    except StreamlitSecretNotFoundError:
        return default


def _postgres(url):
    import psycopg

    # Session pooler or direct connection. Do not fall back to unverified TLS.
    return psycopg.connect(url, sslmode="verify-full", sslrootcert="system",
                           connect_timeout=4, prepare_threshold=None)


@contextmanager
def _transaction():
    url = setting("TF_ANALYTICS_DATABASE_URL")
    if url:
        connection = _postgres(url)
    else:
        LOCAL_DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        connection = sqlite3.connect(LOCAL_DB, timeout=2)
    with closing(connection) as db:
        if url:
            db.execute("SET LOCAL search_path TO tf_analytics")
            db.execute("SET LOCAL statement_timeout = '3s'")
        else:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.executescript(SCHEMA)

        def execute(sql, args=()):
            return db.execute(sql.replace("?", "%s") if url else sql, args)

        # Sessions expire as a unit. Deletion cascades to all their actions.
        execute("DELETE FROM visits WHERE started <= ?", (int(time.time()) - RETENTION,))
        yield execute, bool(url)
        db.commit()


def record(visit, kind, tender=None):
    """Never serialize a visit, row, or request wholesale. Only use named fields."""
    session_id = visit["id"]
    if kind not in KINDS or not re.fullmatch("[0-9a-f]{32}", session_id):
        return False
    title = link = ""
    if kind in ("details", "open"):
        title = tender["title"][:400]
        link = tender["link"]
        if not NOTICE.fullmatch(link):
            return False

    now = int(time.time())
    with _transaction() as (execute, _):
        if kind == "visit":
            source = visit["source"] if visit["source"] in SOURCES else "other"
            labels = [visit[k][:128] for k in ("city", "country", "network", "browser", "os")]
            execute(
                """INSERT INTO visits
                (id, started, source, city, country, network, browser, os, lat, lon)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (session_id, now, source, *labels, visit["lat"], visit["lon"]),
            )
        else:
            # A callback racing with withdrawal must never recreate a deleted visit.
            result = execute(
                """INSERT INTO actions (visit_id, ts, kind, title, link)
                   SELECT id, ?, ?, ?, ? FROM visits WHERE id = ?""",
                (now, kind, title, link, session_id),
            )
            return result.rowcount == 1
    return True


def forget(visit_id):
    with _transaction() as (execute, _):
        execute("DELETE FROM visits WHERE id = ?", (visit_id,))
    return True


def read_events():
    """Uncached, owner-only snapshot. A visit counts even with no further actions."""
    with _transaction() as (execute, persistent):
        cursor = execute(
            """WITH timeline AS (
                 SELECT id AS visit_id, started AS ts, 'visit' AS kind, '' AS title, '' AS link
                 FROM visits
                 UNION ALL
                 SELECT visit_id, ts, kind, title, link FROM actions
               )
               SELECT t.ts, v.id, v.source, v.city, v.country, v.network, v.browser,
                      v.os, v.lat, v.lon, t.kind, t.title, t.link
               FROM visits v JOIN timeline t ON v.id = t.visit_id
               ORDER BY t.ts, CASE WHEN t.kind='visit' THEN 0 ELSE 1 END"""
        )
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor], persistent
