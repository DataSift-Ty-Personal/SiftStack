"""What the inbound team has already done and seen, kept on the install's own disk.

One small SQLite file, <AGENTS_DATA_DIR>/inbound/inbound.db (output/agents/inbound on a workstation,
/data/inbound on the Fly box), apart from the brain's agents.db so the two schemas never collide.
Files the team makes (heatmaps, audits, plans) sit beside it under files/.

Tables:
  grids      every rank grid scan: keyword, when, the metrics, the JSON file it saved
  reviews    every review seen once (a new review is one whose id is not here), the draft reply
  leads      every inbound lead received: its dedupe key, source, channel and evidence, the record
  drafts     every draft made for a person to release (posts, replies, ad changes), by kind
  snapshots  a day's numbers from a source (ads spend, Search Console totals) for week over week
  kv         small settings and marks
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS grids (id INTEGER PRIMARY KEY, keyword TEXT, at TEXT, atrp REAL, solv REAL,
    found INTEGER, points INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS reviews (review_id TEXT PRIMARY KEY, place TEXT, rating INTEGER, at TEXT,
    seen_at TEXT, author TEXT, replied INTEGER DEFAULT 0, draft TEXT);
CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY, key TEXT, received_at TEXT, source TEXT,
    channel TEXT, evidence TEXT, record_uuid TEXT, status TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS leads_key ON leads(key);
CREATE TABLE IF NOT EXISTS drafts (id INTEGER PRIMARY KEY, kind TEXT, at TEXT, status TEXT, subject TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS snapshots (source TEXT, day TEXT, body TEXT, PRIMARY KEY (source, day));
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT, at TEXT);
"""


def data_dir() -> Path:
    base = os.environ.get("INBOUND_DATA_DIR") or ""
    if base:
        return Path(base)
    return Path(os.environ.get("AGENTS_DATA_DIR") or ROOT / "output" / "agents") / "inbound"


def files_dir(*parts: str) -> Path:
    p = data_dir().joinpath("files", *parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conn() -> sqlite3.Connection:
    d = data_dir()
    d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(d / "inbound.db"), timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _run(sql: str, args: tuple = ()) -> list[dict]:
    with _LOCK:
        c = _conn()
        try:
            rows = [dict(r) for r in c.execute(sql, args).fetchall()]
            c.commit()
            return rows
        finally:
            c.close()


# ---- rank grids ---------------------------------------------------------------------------------
def save_grid(result: dict) -> int:
    m = result.get("metrics") or {}
    slug = "".join(ch if ch.isalnum() else "-" for ch in result.get("keyword", "grid").lower()).strip("-")[:60]
    path = files_dir("grids") / ("%s_%s.json" % (slug, result.get("at", now()).replace(":", "").replace("-", "")[:15]))
    path.write_text(json.dumps(result), encoding="utf-8")
    _run("INSERT INTO grids (keyword, at, atrp, solv, found, points, path) VALUES (?,?,?,?,?,?,?)",
         (result.get("keyword"), result.get("at") or now(), m.get("atrp"), m.get("solv"), m.get("found"),
          m.get("points"), str(path)))
    return int(_run("SELECT max(id) AS i FROM grids")[0]["i"])


def last_grid(keyword: str, before_id: int | None = None) -> dict | None:
    rows = _run("SELECT * FROM grids WHERE keyword = ? AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT 1",
                (keyword, before_id, before_id))
    if not rows:
        return None
    try:
        return json.loads(Path(rows[0]["path"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def grid_trend(keyword: str, n: int = 12) -> list[dict]:
    return list(reversed(_run("SELECT at, atrp, solv, found, points FROM grids WHERE keyword = ? ORDER BY id DESC LIMIT ?",
                              (keyword, n))))


# ---- reviews ------------------------------------------------------------------------------------
def new_reviews(reviews: list[dict], place: str = "") -> list[dict]:
    """The reviews whose ids have not been seen, marked seen now. Each review needs an 'id'."""
    fresh = []
    for r in reviews:
        rid = str(r.get("id") or "")
        if not rid:
            continue
        if _run("SELECT 1 AS x FROM reviews WHERE review_id = ?", (rid,)):
            continue
        _run("INSERT INTO reviews (review_id, place, rating, at, seen_at, author, replied) VALUES (?,?,?,?,?,?,?)",
             (rid, place, int(r.get("rating") or 0), str(r.get("at") or ""), now(), str(r.get("author") or "")[:80],
              1 if r.get("replied") else 0))
        fresh.append(r)
    return fresh


def set_review_draft(review_id: str, draft: str) -> None:
    _run("UPDATE reviews SET draft = ? WHERE review_id = ?", (draft, review_id))


def mark_replied(review_id: str) -> None:
    _run("UPDATE reviews SET replied = 1 WHERE review_id = ?", (review_id,))


# ---- leads --------------------------------------------------------------------------------------
def seen_lead(key: str, within_hours: float = 72.0) -> dict | None:
    """The same person sending the same form twice within the window is one lead, not two."""
    rows = _run("SELECT * FROM leads WHERE key = ? ORDER BY id DESC LIMIT 1", (key,))
    if not rows:
        return None
    try:
        then = datetime.strptime(rows[0]["received_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return rows[0]
    age_h = (datetime.now(timezone.utc) - then).total_seconds() / 3600.0
    return rows[0] if age_h <= within_hours else None


def add_lead(lead: dict, channel: str, evidence: str, status: str, record_uuid: str = "") -> int:
    _run("INSERT INTO leads (key, received_at, source, channel, evidence, record_uuid, status, body) VALUES (?,?,?,?,?,?,?,?)",
         (lead.get("key") or "", lead.get("received_at") or now(), lead.get("source_form") or "", channel, evidence,
          record_uuid, status, json.dumps(lead)))
    return int(_run("SELECT max(id) AS i FROM leads")[0]["i"])


def set_lead(lead_id: int, status: str, record_uuid: str = "") -> None:
    _run("UPDATE leads SET status = ?, record_uuid = COALESCE(NULLIF(?, ''), record_uuid) WHERE id = ?",
         (status, record_uuid, lead_id))


def leads_since(day: str) -> list[dict]:
    return _run("SELECT id, key, received_at, source, channel, evidence, record_uuid, status FROM leads "
                "WHERE received_at >= ? ORDER BY id", (day,))


def leads_full_since(day: str) -> list[dict]:
    """As leads_since, with each lead's body (the lead as received) parsed."""
    rows = _run("SELECT id, key, received_at, source, channel, evidence, record_uuid, status, body FROM leads "
                "WHERE received_at >= ? ORDER BY id", (day,))
    for r in rows:
        try:
            r["body"] = json.loads(r.get("body") or "{}")
        except ValueError:
            r["body"] = {}
    return rows


def lead_body(lead_id: int) -> dict:
    """The lead as it was received (click ids, email, phone, consent), for the conversion uploads."""
    rows = _run("SELECT body FROM leads WHERE id = ?", (int(lead_id),))
    try:
        return json.loads(rows[0]["body"] or "{}") if rows else {}
    except ValueError:
        return {}


def grid_keywords() -> list[str]:
    """Every keyword a grid was ever scanned for, the most recently scanned first."""
    return [str(r["keyword"]) for r in _run("SELECT keyword, MAX(id) AS i FROM grids GROUP BY keyword ORDER BY i DESC")
            if r.get("keyword")]


def reviews_since(day: str = "") -> list[dict]:
    """Reviews seen (rating, when written, whether replied), from a day on or all of them."""
    if day:
        return _run("SELECT rating, at, replied FROM reviews WHERE at >= ? ORDER BY at", (day,))
    return _run("SELECT rating, at, replied FROM reviews ORDER BY at")


# ---- drafts and snapshots -----------------------------------------------------------------------
def add_draft(kind: str, subject: str, body: dict, status: str = "draft") -> int:
    _run("INSERT INTO drafts (kind, at, status, subject, body) VALUES (?,?,?,?,?)",
         (kind, now(), status, subject[:200], json.dumps(body)))
    return int(_run("SELECT max(id) AS i FROM drafts")[0]["i"])


def drafts(kind: str, status: str = "draft", limit: int = 50) -> list[dict]:
    rows = _run("SELECT * FROM drafts WHERE kind = ? AND status = ? ORDER BY id DESC LIMIT ?", (kind, status, limit))
    for r in rows:
        r["body"] = json.loads(r["body"] or "{}")
    return rows


def set_draft(draft_id: int, status: str) -> None:
    _run("UPDATE drafts SET status = ? WHERE id = ?", (status, draft_id))


def snapshot(source: str, day: str, body: dict) -> None:
    _run("INSERT OR REPLACE INTO snapshots (source, day, body) VALUES (?,?,?)", (source, day, json.dumps(body)))


def snapshots(source: str, since: str = "") -> list[dict]:
    rows = _run("SELECT day, body FROM snapshots WHERE source = ? AND day >= ? ORDER BY day", (source, since))
    out = []
    for r in rows:
        body = json.loads(r["body"] or "{}")
        row = {"day": r["day"]}           # the row's own day always wins; a body carrying "day" no longer raises
        row.update({k: v for k, v in body.items() if k != "day"} if isinstance(body, dict) else {})
        out.append(row)
    return out


def kv_get(key: str, default: str = "") -> str:
    rows = _run("SELECT value FROM kv WHERE key = ?", (key,))
    return rows[0]["value"] if rows else default


def kv_set(key: str, value: str) -> None:
    _run("INSERT OR REPLACE INTO kv (key, value, at) VALUES (?,?,?)", (key, value, now()))


def kv_items(prefix: str, limit: int = 500) -> list[dict]:
    """Every kv row whose key starts with prefix ({key, value, at}), oldest first. The prefix is matched
    literally (no wildcards from the caller)."""
    p = str(prefix or "")
    rows = _run("SELECT key, value, at FROM kv WHERE substr(key, 1, ?) = ? ORDER BY at, key LIMIT ?",
                (len(p), p, int(limit)))
    return [dict(r) for r in rows]


def kv_del(key: str) -> None:
    _run("DELETE FROM kv WHERE key = ?", (key,))
