"""Automated tests for the AI endpoint, using the pretend LLM server (no real model, no cost).

Run:  pip install pytest httpx  &&  pytest -q
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from fastapi.testclient import TestClient

PORT = 9876
FAKE = f"http://127.0.0.1:{PORT}"
TEXT = {"text": "Finish the client report ASAP"}


def set_mode(mode, times=10**9):
    req = urllib.request.Request(f"{FAKE}/_mode", data=json.dumps({"mode": mode, "times": times}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req).read()


def model_calls() -> int:
    return json.load(urllib.request.urlopen(f"{FAKE}/_calls"))["calls"]


@pytest.fixture(scope="module", autouse=True)
def fake_llm():
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "tests.fake_llm_server:app",
                             "--port", str(PORT), "--log-level", "warning"], env=env)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield
    proc.terminate()


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("LLM_BASE_URL", f"{FAKE}/v1/")
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_MODEL", "fake-model")
    monkeypatch.setenv("LLM_STUB", "0")
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_TIMEOUT", "1")
    monkeypatch.setenv("TASKS_DB", str(tmp_path / "tasks.db"))
    import src.llm.client as llm_client
    import src.llm.triage as triage
    monkeypatch.setattr(llm_client, "BASE_DELAY_SECONDS", 0.01)   # fast retries in tests
    monkeypatch.setattr(llm_client, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(triage, "LOGS_DIR", tmp_path / "logs")
    triage._cache.clear()
    import main
    set_mode("normal", 0)
    return TestClient(main.app)


def test_invalid_input_is_400_and_costs_no_model_call(client):
    before = model_calls()
    for body in ({}, {"text": ""}, {"text": 42}, {"text": "x" * 501}):
        res = client.post("/tasks/triage", json=body)
        assert res.status_code == 400 and "text" in res.json()["error"]
    assert model_calls() == before


def test_stub_mode_makes_no_model_call(client, monkeypatch):
    monkeypatch.setenv("LLM_STUB", "1")
    before = model_calls()
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 200 and res.json()["category"] in {"work", "personal", "errands", "learning", "other"}
    assert model_calls() == before


def test_happy_path_returns_schema_shaped_json(client):
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 200
    assert set(res.json()) == {"category", "priority", "confidence", "reason"}
    assert res.json()["category"] == "work" and res.json()["priority"] == "high"


def test_code_fences_and_chatter_are_stripped(client):
    set_mode("fenced", 1)
    assert client.post("/tasks/triage", json=TEXT).json()["category"] == "work"


def test_one_repair_fixes_a_bad_answer(client):
    set_mode("bad_category", 1)
    before = model_calls()
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 200 and res.json()["category"] == "work"
    assert model_calls() - before == 2          # original + exactly one repair


def test_two_bad_answers_give_422_and_a_quarantine_line(client, tmp_path):
    set_mode("bad_category", 2)
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 422 and "error" in res.json()
    lines = (tmp_path / "logs" / "quarantine.jsonl").read_text().splitlines()
    entry = json.loads(lines[-1])
    assert entry["input"] == TEXT["text"] and entry["prompt_version"] == "triage-v1"


def test_raw_text_is_never_returned(client):
    set_mode("not_json", 2)
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 422
    assert "probably a work task" not in res.text


def test_kill_switch_returns_fallback_without_calling_model(client, monkeypatch):
    monkeypatch.setenv("LLM_ENABLED", "false")
    before = model_calls()
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 200 and res.json()["confidence"] == 0.0
    assert res.headers["X-AI-Status"] == "disabled"
    assert model_calls() == before


def test_401_fails_fast_and_is_never_retried(client):
    set_mode("unauthorized")
    before = model_calls()
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 502
    assert model_calls() - before == 1


def test_429_and_500_are_retried(client):
    set_mode("rate_limited", 2)
    assert client.post("/tasks/triage", json=TEXT).status_code == 200
    set_mode("server_error", 99)
    before = model_calls()
    assert client.post("/tasks/triage", json={"text": "A different task"}).status_code == 503
    assert model_calls() - before == 4           # 1 try + 3 retries, then give up


def test_slow_model_gives_504(client):
    set_mode("slow", 99)
    res = client.post("/tasks/triage", json=TEXT)
    assert res.status_code == 504


def test_every_call_is_cost_logged(client, tmp_path):
    client.post("/tasks/triage", json=TEXT)
    entry = json.loads((tmp_path / "logs" / "llm_calls.jsonl").read_text().splitlines()[-1])
    for field in ("prompt_version", "model", "input_tokens", "output_tokens", "duration_ms", "repair"):
        assert field in entry


def test_extra_cache_skips_the_model_for_a_repeated_task(client):
    import src.llm.triage as triage
    triage._cache.clear()
    first = client.post("/tasks/triage", json={"text": "Pick up the parcel today"}).json()
    before = model_calls()
    again = client.post("/tasks/triage", json={"text": "  pick UP the parcel   today "}).json()
    assert again == first and model_calls() == before


def test_extra_cache_key_includes_prompt_version(monkeypatch):
    import src.llm.triage as triage
    k1 = triage.cache_key("Buy milk")
    monkeypatch.setattr(triage, "PROMPT_VERSION", "triage-v2")
    assert triage.cache_key("Buy milk") != k1
