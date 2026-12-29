"""All SQLite code. Rows are returned as sqlite3.Row."""

import sqlite3
from datetime import datetime, timezone

# ON UPDATE CASCADE lets a changed Telegram chat ID reach every table at once.
SCHEMA = """
CREATE TABLE IF NOT EXISTS classes (
    chat_id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'km'))
);
CREATE TABLE IF NOT EXISTS students (
    chat_id INTEGER NOT NULL REFERENCES classes (chat_id) ON UPDATE CASCADE,
    user_id INTEGER NOT NULL,
    student_no INTEGER NOT NULL,
    name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    PRIMARY KEY (chat_id, user_id),
    UNIQUE (chat_id, student_no)
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL REFERENCES classes (chat_id) ON UPDATE CASCADE,
    topic TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'draft', 'locked', 'cancelled')),
    group_size INTEGER,
    draft_no INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_project
    ON projects (chat_id) WHERE status IN ('open', 'draft');
CREATE TABLE IF NOT EXISTS skips (
    project_id INTEGER NOT NULL REFERENCES projects (id),
    user_id INTEGER NOT NULL,
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE IF NOT EXISTS assignments (
    project_id INTEGER NOT NULL REFERENCES projects (id),
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    group_no INTEGER NOT NULL,
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE IF NOT EXISTS exercise_picks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL REFERENCES classes (chat_id) ON UPDATE CASCADE,
    round_no INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    picked_at TEXT NOT NULL,
    UNIQUE (chat_id, round_no, user_id)
);
CREATE INDEX IF NOT EXISTS exercise_picks_by_chat
    ON exercise_picks (chat_id, round_no, id);
"""


def connect(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(classes)")}
    if "language" not in columns:
        with conn:
            conn.execute(
                "ALTER TABLE classes ADD COLUMN language TEXT NOT NULL DEFAULT 'en' "
                "CHECK (language IN ('en', 'km'))"
            )
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- Classes ---


def create_class(conn, chat_id: int) -> None:
    """Create the class. An existing class and its students are kept."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO classes (chat_id, created_at) VALUES (?, ?)",
            (chat_id, _now()),
        )


def class_exists(conn, chat_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM classes WHERE chat_id = ?", (chat_id,)).fetchone()
    return row is not None


def get_language(conn, chat_id: int) -> str:
    """Return the class language, or English when there is no class."""
    row = conn.execute(
        "SELECT language FROM classes WHERE chat_id = ?", (chat_id,)
    ).fetchone()
    return row["language"] if row else "en"


def set_language(conn, chat_id: int, language: str) -> None:
    with conn:
        conn.execute(
            "UPDATE classes SET language = ? WHERE chat_id = ?", (language, chat_id)
        )


def change_chat_id(conn, old_id: int, new_id: int) -> bool:
    """Move a class to a new chat ID. Return False if there was nothing to move."""
    if not class_exists(conn, old_id) or class_exists(conn, new_id):
        return False
    with conn:
        conn.execute("UPDATE classes SET chat_id = ? WHERE chat_id = ?", (new_id, old_id))
    return True


# --- Students ---


def add_student(conn, chat_id: int, user_id: int, name: str) -> bool:
    """Add or reactivate a student. Return False if they were already active."""
    student = get_student(conn, chat_id, user_id)
    with conn:
        if student is None:
            conn.execute(
                """INSERT INTO students (chat_id, user_id, student_no, name)
                   SELECT ?, ?, COALESCE(MAX(student_no), 0) + 1, ?
                   FROM students WHERE chat_id = ?""",
                (chat_id, user_id, name, chat_id),
            )
        else:
            conn.execute(
                "UPDATE students SET active = 1, name = ? WHERE chat_id = ? AND user_id = ?",
                (name, chat_id, user_id),
            )
    return student is None or not student["active"]


def refresh_name(conn, chat_id: int, user_id: int, name: str) -> None:
    with conn:
        conn.execute(
            "UPDATE students SET name = ? WHERE chat_id = ? AND user_id = ?",
            (name, chat_id, user_id),
        )


def deactivate_student(conn, chat_id: int, user_id: int) -> None:
    with conn:
        conn.execute(
            "UPDATE students SET active = 0 WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )


def get_student(conn, chat_id: int, user_id: int):
    """Return a student, active or not, or None."""
    return conn.execute(
        "SELECT * FROM students WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
    ).fetchone()


def active_students(conn, chat_id: int) -> list:
    return conn.execute(
        "SELECT * FROM students WHERE chat_id = ? AND active = 1 ORDER BY student_no",
        (chat_id,),
    ).fetchall()


# --- Projects ---


def create_project(conn, chat_id: int, topic: str) -> tuple[int, bool]:
    """Create a project and return its ID and whether it replaced a current one."""
    with conn:
        cancelled = conn.execute(
            """UPDATE projects SET status = 'cancelled'
               WHERE chat_id = ? AND status IN ('open', 'draft')""",
            (chat_id,),
        ).rowcount
        project_id = conn.execute(
            "INSERT INTO projects (chat_id, topic, created_at) VALUES (?, ?, ?)",
            (chat_id, topic, _now()),
        ).lastrowid
    return project_id, cancelled > 0


def get_project(conn, chat_id: int, project_id: int):
    """Return a project, but only if it belongs to this chat."""
    return conn.execute(
        "SELECT * FROM projects WHERE id = ? AND chat_id = ?", (project_id, chat_id)
    ).fetchone()


def current_project(conn, chat_id: int):
    return conn.execute(
        "SELECT * FROM projects WHERE chat_id = ? AND status IN ('open', 'draft')",
        (chat_id,),
    ).fetchone()


def set_skip(conn, project_id: int, user_id: int, skip: bool) -> bool:
    """Skip or rejoin a project. Return False if nothing changed."""
    if skip:
        sql = "INSERT OR IGNORE INTO skips (project_id, user_id) VALUES (?, ?)"
    else:
        sql = "DELETE FROM skips WHERE project_id = ? AND user_id = ?"
    with conn:
        return conn.execute(sql, (project_id, user_id)).rowcount > 0


def skipped_ids(conn, project_id: int) -> set[int]:
    rows = conn.execute("SELECT user_id FROM skips WHERE project_id = ?", (project_id,))
    return {row["user_id"] for row in rows}


def participants(conn, project_id: int) -> list:
    """Return the active students in the class, minus this project's skips."""
    return conn.execute(
        """SELECT s.* FROM students s JOIN projects p ON p.chat_id = s.chat_id
           WHERE p.id = ? AND s.active = 1
             AND s.user_id NOT IN (SELECT user_id FROM skips WHERE project_id = p.id)
           ORDER BY s.student_no""",
        (project_id,),
    ).fetchall()


# --- Groups ---


def save_groups(conn, project_id: int, size: int, groups: list[list]) -> None:
    """Replace the project's groups with a new draft."""
    with conn:
        updated = conn.execute(
            """UPDATE projects SET status = 'draft', group_size = ?, draft_no = draft_no + 1
               WHERE id = ? AND status IN ('open', 'draft')""",
            (size, project_id),
        ).rowcount
        if not updated:
            raise ValueError("Only a current project can be changed")
        conn.execute("DELETE FROM assignments WHERE project_id = ?", (project_id,))
        conn.executemany(
            "INSERT INTO assignments (project_id, user_id, name, group_no) VALUES (?, ?, ?, ?)",
            [
                (project_id, student["user_id"], student["name"], group_no)
                for group_no, group in enumerate(groups, start=1)
                for student in group
            ],
        )


def get_groups(conn, project_id: int) -> list[list[str]]:
    """Return the names in each group of the last spin."""
    rows = conn.execute(
        "SELECT name, group_no FROM assignments WHERE project_id = ? ORDER BY group_no, rowid",
        (project_id,),
    )
    groups: dict[int, list[str]] = {}
    for row in rows:
        groups.setdefault(row["group_no"], []).append(row["name"])
    return list(groups.values())


def lock_project(conn, project_id: int) -> bool:
    """Lock a draft. Return False if the participants changed since the last spin."""
    rows = conn.execute("SELECT user_id FROM assignments WHERE project_id = ?", (project_id,))
    assigned = {row["user_id"] for row in rows}
    if assigned != {student["user_id"] for student in participants(conn, project_id)}:
        return False
    with conn:
        conn.execute(
            "UPDATE projects SET status = 'locked' WHERE id = ? AND status = 'draft'",
            (project_id,),
        )
    return True


# --- Exercises ---


def exercise_round(conn, chat_id: int) -> int:
    """Return the chat's current exercise round, or 0 if there are no picks yet."""
    row = conn.execute(
        "SELECT MAX(round_no) AS round_no FROM exercise_picks WHERE chat_id = ?",
        (chat_id,),
    ).fetchone()
    return row["round_no"] or 0


def exercise_picks(conn, chat_id: int, round_no: int) -> list:
    return conn.execute(
        "SELECT * FROM exercise_picks WHERE chat_id = ? AND round_no = ? ORDER BY id",
        (chat_id, round_no),
    ).fetchall()


def last_exercise_pick(conn, chat_id: int) -> int | None:
    """Return the user ID of the chat's most recent exercise pick, or None."""
    row = conn.execute(
        "SELECT user_id FROM exercise_picks WHERE chat_id = ? ORDER BY id DESC LIMIT 1",
        (chat_id,),
    ).fetchone()
    return row["user_id"] if row else None


def save_exercise_picks(conn, chat_id: int, picks: list[tuple[int, int, str]]) -> list[int]:
    """Save (round_no, user_id, title) picks in one transaction. Return their row IDs."""
    now = _now()
    pick_ids = []
    with conn:
        for round_no, user_id, title in picks:
            cursor = conn.execute(
                """INSERT INTO exercise_picks (chat_id, round_no, user_id, title, picked_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (chat_id, round_no, user_id, title, now),
            )
            pick_ids.append(cursor.lastrowid)
    return pick_ids


def clear_exercise_picks(conn, chat_id: int) -> None:
    """Delete every exercise pick for the chat, starting a new session."""
    with conn:
        conn.execute("DELETE FROM exercise_picks WHERE chat_id = ?", (chat_id,))


def delete_exercise_picks(conn, pick_ids: list[int]) -> None:
    """Remove exercise picks that could not be announced."""
    if not pick_ids:
        return
    with conn:
        conn.executemany(
            "DELETE FROM exercise_picks WHERE id = ?", [(pick_id,) for pick_id in pick_ids]
        )
