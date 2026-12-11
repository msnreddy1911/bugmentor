"""
SQLite database layer for BugMentor AI.
Manages two relational tables:
  - mistake_patterns: tracks recurring bug categories, counts, and prevention tips
  - debug_sessions: stores each debugging session (code, error text, optional screenshot, analysis)
"""

import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
UPLOAD_DIR = os.path.join(INSTANCE_DIR, "uploads")
DB_PATH = os.path.join(INSTANCE_DIR, "bugmentor.db")


@contextmanager
def get_connection(db_path: str = DB_PATH):
    """Yield a SQLite connection with Row access and foreign key enforcement enabled."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str = DB_PATH, seed_sample: bool = True) -> None:
    """Create database tables and indexes if they do not exist, and optionally seed starter records."""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS mistake_patterns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tag_name TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL DEFAULT 'Runtime',
                occurrence_count INTEGER NOT NULL DEFAULT 0,
                prevention_tip TEXT NOT NULL DEFAULT '',
                last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS debug_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'Python',
                code TEXT NOT NULL DEFAULT '',
                error_message TEXT NOT NULL DEFAULT '',
                image_filename TEXT NOT NULL DEFAULT '',
                root_cause TEXT NOT NULL,
                explanation TEXT NOT NULL,
                progressive_hint TEXT NOT NULL,
                fixed_code TEXT NOT NULL,
                pattern_id INTEGER,
                is_resolved INTEGER NOT NULL DEFAULT 0,
                engine TEXT NOT NULL DEFAULT 'gemini',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (pattern_id) REFERENCES mistake_patterns(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_created ON debug_sessions(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_sessions_language ON debug_sessions(language);
            CREATE INDEX IF NOT EXISTS idx_sessions_pattern ON debug_sessions(pattern_id);
            CREATE INDEX IF NOT EXISTS idx_patterns_count ON mistake_patterns(occurrence_count DESC);
            """
        )

        if seed_sample:
            existing = conn.execute("SELECT COUNT(*) AS cnt FROM debug_sessions").fetchone()["cnt"]
            if existing == 0:
                _seed_initial_records(conn)


def _upsert_pattern(
    conn: sqlite3.Connection,
    tag_name: str,
    category: str,
    prevention_tip: str,
) -> int:
    """Find or create a mistake pattern row and increment its occurrence count."""
    clean_tag = (tag_name or "General Logic Bug").strip()
    clean_cat = (category or "Runtime").strip()
    clean_tip = (prevention_tip or "Add boundary checks and unit tests for edge cases.").strip()

    row = conn.execute(
        "SELECT id FROM mistake_patterns WHERE LOWER(tag_name) = LOWER(?)",
        (clean_tag,),
    ).fetchone()

    if row:
        pattern_id = row["id"]
        conn.execute(
            """
            UPDATE mistake_patterns
            SET occurrence_count = occurrence_count + 1,
                prevention_tip = CASE WHEN ? != '' THEN ? ELSE prevention_tip END,
                last_seen_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (clean_tip, clean_tip, pattern_id),
        )
        return pattern_id

    cur = conn.execute(
        """
        INSERT INTO mistake_patterns (tag_name, category, occurrence_count, prevention_tip)
        VALUES (?, ?, 1, ?)
        """,
        (clean_tag, clean_cat, clean_tip),
    )
    return cur.lastrowid


def _seed_initial_records(conn: sqlite3.Connection) -> None:
    """Insert two realistic starter debug sessions so History and Common Mistakes are populated."""
    samples = [
        {
            "title": "Off-by-one loop reading student scores",
            "language": "Python",
            "code": (
                "scores = [84, 91, 77, 95]\n"
                "total = 0\n"
                "for i in range(len(scores) + 1):\n"
                "    total += scores[i]\n"
                "print('Average:', total / len(scores))"
            ),
            "error_message": "IndexError: list index out of range (line 4)",
            "root_cause": "The loop iterates up to index 4, but a 4-item list only has valid indices 0 through 3.",
            "explanation": (
                "In Python, list indexing starts at 0. Because scores has 4 items, the last valid index is 3. "
                "Using range(len(scores) + 1) generates 0, 1, 2, 3, 4—so on the final iteration, scores[4] crashes with IndexError."
            ),
            "progressive_hint": (
                "Check the upper bound passed to range(). What is the last index of a 4-element list, "
                "and do you even need an index variable to sum items in Python?"
            ),
            "fixed_code": (
                "scores = [84, 91, 77, 95]\n"
                "total = 0\n"
                "for score in scores:\n"
                "    total += score\n"
                "print('Average:', total / len(scores))"
            ),
            "mistake_tag": "IndexError / Off-by-One",
            "mistake_category": "Boundary",
            "prevention_tip": "Prefer direct iteration (for item in items) instead of manual index ranges whenever possible.",
            "is_resolved": 1,
        },
        {
            "title": "Reading property of undefined API response",
            "language": "JavaScript",
            "code": (
                "async function loadUserName(userId) {\n"
                "  const res = await fetch('/api/users/' + userId);\n"
                "  const data = await res.json();\n"
                "  return data.profile.fullName.toUpperCase();\n"
                "}"
            ),
            "error_message": "TypeError: Cannot read properties of undefined (reading 'fullName')",
            "root_cause": "data.profile is undefined when the user record has no nested profile object or the request returned an error payload.",
            "explanation": (
                "JavaScript throws a TypeError whenever you try to access a nested property on null or undefined. "
                "Here, res.ok was never checked and data.profile was assumed to always exist."
            ),
            "progressive_hint": (
                "Verify res.ok before parsing, and look at how JavaScript optional chaining (?.) safely accesses nested properties."
            ),
            "fixed_code": (
                "async function loadUserName(userId) {\n"
                "  const res = await fetch('/api/users/' + userId);\n"
                "  if (!res.ok) throw new Error('Failed to load user');\n"
                "  const data = await res.json();\n"
                "  return (data?.profile?.fullName ?? 'Unknown User').toUpperCase();\n"
                "}"
            ),
            "mistake_tag": "Null / Undefined Access",
            "mistake_category": "Type Safety",
            "prevention_tip": "Guard external API payloads with optional chaining (?.) and nullish coalescing (??).",
            "is_resolved": 0,
        },
    ]

    for item in samples:
        pid = _upsert_pattern(
            conn,
            item["mistake_tag"],
            item["mistake_category"],
            item["prevention_tip"],
        )
        conn.execute(
            """
            INSERT INTO debug_sessions (
                title, language, code, error_message, image_filename,
                root_cause, explanation, progressive_hint, fixed_code,
                pattern_id, is_resolved, engine
            ) VALUES (?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, 'sample')
            """,
            (
                item["title"],
                item["language"],
                item["code"],
                item["error_message"],
                item["root_cause"],
                item["explanation"],
                item["progressive_hint"],
                item["fixed_code"],
                pid,
                item["is_resolved"],
            ),
        )


def _row_to_session(row: sqlite3.Row) -> Dict[str, Any]:
    """Convert a joined debug_sessions row into an API-ready dictionary."""
    image_filename = row["image_filename"] or ""
    return {
        "id": row["id"],
        "title": row["title"],
        "language": row["language"],
        "code": row["code"],
        "error_message": row["error_message"],
        "image_filename": image_filename,
        "image_url": f"/uploads/{image_filename}" if image_filename else "",
        "root_cause": row["root_cause"],
        "explanation": row["explanation"],
        "progressive_hint": row["progressive_hint"],
        "fixed_code": row["fixed_code"],
        "mistake_tag": row["mistake_tag"] or "General Logic Bug",
        "mistake_category": row["mistake_category"] or "Runtime",
        "prevention_tip": row["prevention_tip"] or "",
        "is_resolved": bool(row["is_resolved"]),
        "engine": row["engine"],
        "created_at": row["created_at"],
    }


def save_session(payload: Dict[str, Any], db_path: str = DB_PATH) -> Dict[str, Any]:
    """Persist a new debug session and update its linked mistake pattern counter."""
    with get_connection(db_path) as conn:
        pattern_id = _upsert_pattern(
            conn,
            payload.get("mistake_tag", "General Logic Bug"),
            payload.get("mistake_category", "Runtime"),
            payload.get("prevention_tip", ""),
        )
        cur = conn.execute(
            """
            INSERT INTO debug_sessions (
                title, language, code, error_message, image_filename,
                root_cause, explanation, progressive_hint, fixed_code,
                pattern_id, is_resolved, engine
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                payload["title"],
                payload["language"],
                payload.get("code", ""),
                payload.get("error_message", ""),
                payload.get("image_filename", ""),
                payload["root_cause"],
                payload["explanation"],
                payload["progressive_hint"],
                payload["fixed_code"],
                pattern_id,
                payload.get("engine", "gemini"),
            ),
        )
        session_id = cur.lastrowid

        row = conn.execute(
            """
            SELECT s.*,
                   p.tag_name AS mistake_tag,
                   p.category AS mistake_category,
                   p.prevention_tip AS prevention_tip
            FROM debug_sessions s
            LEFT JOIN mistake_patterns p ON p.id = s.pattern_id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        return _row_to_session(row)


def list_sessions(
    search: str = "",
    language: str = "All",
    tag: str = "All",
    resolved_only: bool = False,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    """Return saved debug sessions ordered newest first, with optional filters."""
    clauses = []
    params: List[Any] = []

    if search.strip():
        pat = f"%{search.strip()}%"
        clauses.append("(s.title LIKE ? OR s.code LIKE ? OR s.error_message LIKE ? OR s.root_cause LIKE ?)")
        params.extend([pat, pat, pat, pat])

    if language and language != "All":
        clauses.append("s.language = ?")
        params.append(language)

    if tag and tag != "All":
        clauses.append("p.tag_name = ?")
        params.append(tag)

    if resolved_only:
        clauses.append("s.is_resolved = 1")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT s.*,
               p.tag_name AS mistake_tag,
               p.category AS mistake_category,
               p.prevention_tip AS prevention_tip
        FROM debug_sessions s
        LEFT JOIN mistake_patterns p ON p.id = s.pattern_id
        {where_sql}
        ORDER BY s.created_at DESC, s.id DESC
    """

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_session(r) for r in rows]


def get_session(session_id: int, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    """Fetch a single debug session by ID."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT s.*,
                   p.tag_name AS mistake_tag,
                   p.category AS mistake_category,
                   p.prevention_tip AS prevention_tip
            FROM debug_sessions s
            LEFT JOIN mistake_patterns p ON p.id = s.pattern_id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        return _row_to_session(row) if row else None


def toggle_resolved(session_id: int, db_path: str = DB_PATH) -> Optional[bool]:
    """Toggle resolved status on a debug session."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT is_resolved FROM debug_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return None
        new_val = 0 if row["is_resolved"] else 1
        conn.execute("UPDATE debug_sessions SET is_resolved = ? WHERE id = ?", (new_val, session_id))
        return bool(new_val)


def delete_session(session_id: int, db_path: str = DB_PATH) -> Optional[str]:
    """
    Delete a debug session and sync pattern counts.
    Returns the associated image_filename (possibly empty string) if deleted, or None if not found.
    """
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT pattern_id, image_filename FROM debug_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not row:
            return None

        pattern_id = row["pattern_id"]
        image_filename = row["image_filename"] or ""

        conn.execute("DELETE FROM debug_sessions WHERE id = ?", (session_id,))

        if pattern_id is not None:
            remaining = conn.execute(
                "SELECT COUNT(*) AS cnt FROM debug_sessions WHERE pattern_id = ?",
                (pattern_id,),
            ).fetchone()["cnt"]
            if remaining == 0:
                conn.execute("DELETE FROM mistake_patterns WHERE id = ?", (pattern_id,))
            else:
                conn.execute(
                    "UPDATE mistake_patterns SET occurrence_count = ? WHERE id = ?",
                    (remaining, pattern_id),
                )

        return image_filename


def list_patterns(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """Return mistake patterns ordered by frequency with latest example title."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT p.id,
                   p.tag_name,
                   p.category,
                   p.occurrence_count,
                   p.prevention_tip,
                   p.last_seen_at,
                   (
                       SELECT s.title
                       FROM debug_sessions s
                       WHERE s.pattern_id = p.id
                       ORDER BY s.created_at DESC, s.id DESC
                       LIMIT 1
                   ) AS latest_session_title
            FROM mistake_patterns p
            WHERE p.occurrence_count > 0
            ORDER BY p.occurrence_count DESC, p.last_seen_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def get_stats(db_path: str = DB_PATH) -> Dict[str, Any]:
    """Compute dashboard statistics from SQLite."""
    with get_connection(db_path) as conn:
        s_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_sessions,
                SUM(CASE WHEN is_resolved = 1 THEN 1 ELSE 0 END) AS resolved_sessions,
                SUM(CASE WHEN image_filename != '' THEN 1 ELSE 0 END) AS sessions_with_images
            FROM debug_sessions
            """
        ).fetchone()
        p_row = conn.execute(
            "SELECT COUNT(*) AS total_patterns FROM mistake_patterns WHERE occurrence_count > 0"
        ).fetchone()
        top_row = conn.execute(
            """
            SELECT tag_name, occurrence_count
            FROM mistake_patterns
            WHERE occurrence_count > 0
            ORDER BY occurrence_count DESC, last_seen_at DESC
            LIMIT 1
            """
        ).fetchone()

        return {
            "total_sessions": s_row["total_sessions"] or 0,
            "resolved_sessions": s_row["resolved_sessions"] or 0,
            "sessions_with_images": s_row["sessions_with_images"] or 0,
            "total_patterns": p_row["total_patterns"] or 0,
            "top_mistake": top_row["tag_name"] if top_row else "None yet",
        }
