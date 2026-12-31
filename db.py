"""Everything about storing tasks in SQLite lives in this file.

The API (main.py) never touches SQL directly: it calls these small functions.
"""
import os
import sqlite3
from typing import Optional

# The database is one file next to the code. Tests point it somewhere else.
DB_PATH = os.environ.get("TASKS_DB", "tasks.db")

EXAMPLE_TASKS = ["Learn FastAPI", "Connect it to SQLite", "Push it to GitHub"]

COLUMNS = "id, title, done, created_at, updated_at"
NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"  # current time in UTC, ISO format


def connect() -> sqlite3.Connection:
    """Open the database file. Rows come back as dict-like objects."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create the tasks table if it is missing, and add 3 example tasks only
    the very first time (when the table is empty)."""
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id    INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT    NOT NULL,
                done  BOOLEAN NOT NULL DEFAULT 0
            )
            """
        )
        # Extra: timestamps. Add the columns to databases created before this feature.
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)")}
        for column in ("created_at", "updated_at"):
            if column not in existing:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {column} TEXT")
                conn.execute(f"UPDATE tasks SET {column} = {NOW} WHERE {column} IS NULL")

        (count,) = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()
        if count == 0:
            conn.executemany(
                f"INSERT INTO tasks (title, created_at, updated_at) VALUES (?, {NOW}, {NOW})",
                [(title,) for title in EXAMPLE_TASKS],
            )


def to_dict(row: sqlite3.Row) -> dict:
    """SQLite stores booleans as 0/1; turn a row into a normal task dict."""
    task = dict(row)
    task["done"] = bool(task["done"])
    return task


def list_tasks(done: Optional[bool] = None, search: Optional[str] = None,
               sort: str = "id") -> list[dict]:
    """Read tasks. Filtering, searching and sorting all happen in SQL."""
    query = f"SELECT {COLUMNS} FROM tasks"
    conditions, params = [], []
    if done is not None:
        conditions.append("done = ?")
        params.append(int(done))
    if search:
        conditions.append("title LIKE ?")  # LIKE ignores upper/lower case for English letters
        params.append(f"%{search}%")
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    # Only two fixed choices (never user text) go into ORDER BY, so it is safe.
    query += " ORDER BY title COLLATE NOCASE, id" if sort == "title" else " ORDER BY id"
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [to_dict(row) for row in rows]


def get_task(task_id: int):
    with connect() as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM tasks WHERE id = ?",
                           (task_id,)).fetchone()
    return to_dict(row) if row else None


def create_task(title: str) -> dict:
    with connect() as conn:
        cursor = conn.execute(
            f"INSERT INTO tasks (title, done, created_at, updated_at) VALUES (?, 0, {NOW}, {NOW})",
            (title,),
        )
        new_id = cursor.lastrowid
    return get_task(new_id)


def update_task(task_id: int, title=None, done=None):
    """Change only the fields that were sent. Returns the updated task."""
    with connect() as conn:
        if title is not None:
            conn.execute("UPDATE tasks SET title = ? WHERE id = ?", (title, task_id))
        if done is not None:
            conn.execute("UPDATE tasks SET done = ? WHERE id = ?", (int(done), task_id))
        conn.execute(f"UPDATE tasks SET updated_at = {NOW} WHERE id = ?", (task_id,))
    return get_task(task_id)


def delete_task(task_id: int) -> bool:
    """Delete one task. Returns False if there was no task with that id."""
    with connect() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return cursor.rowcount > 0


def stats() -> dict:
    """Let SQL do the counting instead of Python."""
    with connect() as conn:
        total, done = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(done), 0) FROM tasks").fetchone()
    return {"total": total, "done": done, "open": total - done}


def reset() -> None:
    """Delete everything and start again with the 3 example tasks (ids from 1)."""
    with connect() as conn:
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'tasks'")
    init_db()
