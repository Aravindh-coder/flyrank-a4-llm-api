"""Automated checks for every requirement in the assignment.

Run:  pip install pytest httpx  &&  pytest -q
The tests use a temporary database file, so your real tasks.db is never touched.
"""
import importlib
import os
import sqlite3
import tempfile

import pytest

TEST_DB = os.path.join(tempfile.mkdtemp(), "test_tasks.db")
os.environ["TASKS_DB"] = TEST_DB

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import main  # noqa: E402

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fresh_tasks():
    client.post("/reset")


def test_database_file_and_table_are_created_automatically():
    assert os.path.exists(TEST_DB)
    tables = sqlite3.connect(TEST_DB).execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert ("tasks",) in tables


def test_examples_are_inserted_only_once():
    for _ in range(3):          # simulate three server starts
        db.init_db()
        importlib.reload(main)
    assert len(client.get("/tasks").json()) == 3


def test_data_survives_a_restart():
    client.post("/tasks", json={"title": "Buy milk"})
    importlib.reload(db)        # throw away everything in memory...
    importlib.reload(main)
    fresh_client = TestClient(main.app)
    titles = [t["title"] for t in fresh_client.get("/tasks").json()]
    assert "Buy milk" in titles  # ...and the task is still there


def test_rows_really_are_in_sqlite():
    client.post("/tasks", json={"title": "Stored on disk"})
    rows = sqlite3.connect(TEST_DB).execute("SELECT title FROM tasks").fetchall()
    assert ("Stored on disk",) in rows


def test_crud_behaves_exactly_like_a1():
    res = client.post("/tasks", json={"title": "Walk the dog"})
    assert res.status_code == 201
    task = res.json()
    assert task["id"] == 4 and task["done"] is False
    assert client.get("/tasks/4").status_code == 200
    res = client.put("/tasks/4", json={"done": True})
    assert res.status_code == 200 and res.json()["done"] is True
    assert client.delete("/tasks/4").status_code == 204
    assert client.get("/tasks/4").status_code == 404


def test_errors():
    assert client.get("/tasks/99").json() == {"error": "Task 99 not found"}
    assert client.post("/tasks", json={}).status_code == 400
    assert client.post("/tasks", json={"title": ""}).status_code == 400
    assert client.put("/tasks/99", json={"done": True}).status_code == 404
    assert client.put("/tasks/1", json={}).status_code == 400
    assert client.delete("/tasks/99").status_code == 404


def test_manual_sql_changes_show_up_in_the_api():
    with sqlite3.connect(TEST_DB) as conn:
        conn.execute("UPDATE tasks SET done = 1")
    assert all(t["done"] for t in client.get("/tasks").json())


def test_extra_search_filter_sort_stats():
    client.post("/tasks", json={"title": "buy milk"})
    client.put("/tasks/1", json={"done": True})
    assert [t["id"] for t in client.get("/tasks?search=MILK").json()] == [4]
    assert [t["id"] for t in client.get("/tasks?done=true").json()] == [1]
    titles = [t["title"] for t in client.get("/tasks?sort=title").json()]
    assert titles == sorted(titles, key=str.lower)
    assert client.get("/stats").json() == {"total": 4, "done": 1, "open": 3}
    assert client.get("/tasks?sort=nonsense").status_code == 400


def test_extra_timestamps():
    task = client.post("/tasks", json={"title": "Timed"}).json()
    assert task["created_at"] and task["updated_at"]
    assert task["created_at"].endswith("Z")
