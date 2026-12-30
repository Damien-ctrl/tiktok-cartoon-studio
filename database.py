import json
import sqlite3
import unicodedata
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS series (
 series_id TEXT PRIMARY KEY, series_title TEXT NOT NULL,
 total_parts INTEGER NOT NULL CHECK(total_parts BETWEEN 1 AND 4),
 current_part INTEGER NOT NULL CHECK(current_part BETWEEN 0 AND total_parts),
 character_sheet TEXT NOT NULL, visual_seed INTEGER NOT NULL,
 story_outline_json TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('ACTIVE','COMPLETED')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 premise_key TEXT UNIQUE NOT NULL, voice TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS episodes (
 id INTEGER PRIMARY KEY, series_id TEXT NOT NULL REFERENCES series(series_id),
 part_number INTEGER NOT NULL CHECK(part_number BETWEEN 1 AND total_parts),
 total_parts INTEGER NOT NULL, title TEXT NOT NULL, moral_theme TEXT NOT NULL,
 tiktok_publish_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'SCRIPTED',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 script_json TEXT NOT NULL, UNIQUE(series_id,part_number)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON series(status) WHERE status='ACTIVE';
"""


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        columns = {r[1] for r in db.execute("PRAGMA table_info(episodes)")}
        for column in ("video_hash","post_mode","artifact_run","account_id"):
            if column not in columns:
                db.execute(f"ALTER TABLE episodes ADD COLUMN {column} TEXT")
        with db:
            yield db
    finally:
        db.close()


def active(db):
    return db.execute("""SELECT * FROM series WHERE status='ACTIVE'
                       AND total_parts>1 AND current_part<total_parts""").fetchone()


def key(text):
    return ''.join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def save(db, episode, new):
    e = episode
    sid, p, n = e["series_id"], e["part_number"], e["total_parts"]
    db.execute("BEGIN IMMEDIATE")
    if new:
        db.execute("""INSERT INTO series
          (series_id,series_title,total_parts,current_part,character_sheet,visual_seed,
           story_outline_json,status,premise_key,voice)
          VALUES (?,?,?,0,?,?,?,'ACTIVE',?,?)""",
          (sid,e["series_title"],n,e["character_sheet"],e["visual_seed"],
           e["story_outline_json"],key(e["premise"]),e["voice"]))
    if not db.execute("""SELECT 1 FROM series WHERE series_id=? AND current_part=?
                     AND total_parts=? AND status='ACTIVE'""",(sid,p-1,n)).fetchone():
        raise RuntimeError("Stale or nonconsecutive part")
    db.execute("""INSERT INTO episodes
      (series_id,part_number,total_parts,title,moral_theme,script_json)
      VALUES (?,?,?,?,?,?)""", (sid,p,n,e["title"],e["moral_theme"],
                               json.dumps(e,ensure_ascii=False)))
    db.commit()


def published(conn, episode_id):
    """Atomic and idempotent even if a status response is delivered twice."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        e = conn.execute("SELECT * FROM episodes WHERE id=?", (episode_id,)).fetchone()
        if e["status"] == "PUBLISHED":
            return
        if not e["tiktok_publish_id"] or e["status"] not in ("UPLOADING","PROCESSING","DRAFT"):
            raise ValueError("Missing TikTok publication receipt")
        p = e["part_number"]
        result = conn.execute("""UPDATE series SET current_part=?,status=?
            WHERE series_id=? AND current_part=? AND status='ACTIVE'""",
            (p,"COMPLETED" if p==e["total_parts"] else "ACTIVE",e["series_id"],p-1))
        if result.rowcount != 1:
            raise ValueError("Publication out of order")
        conn.execute("UPDATE episodes SET status='PUBLISHED' WHERE id=?", (episode_id,))
