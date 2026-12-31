"""A pretend LLM server that speaks the OpenAI chat-completions format.

Used only by the tests, so they run offline, cost nothing and can force the
nasty cases on purpose: broken JSON, wrong categories, slow answers, 429/500/401.

Start alone:  uvicorn tests.fake_llm_server:app --port 9999
Control it:   POST /_mode {"mode": "...", "times": N}   (see MODES below)
"""
import asyncio
import json
import re
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()

# normal        -> good JSON (simple keyword rules)
# fenced        -> good JSON wrapped in ```json fences and chatty text
# bad_category  -> category "urgent-stuff" (not in the list)
# not_json      -> plain prose, no JSON at all
# slow          -> sleeps longer than any sane timeout
# rate_limited  -> HTTP 429
# server_error  -> HTTP 500
# unauthorized  -> HTTP 401
STATE = {"mode": "normal", "times": 0, "calls": 0}


@app.post("/_mode")
async def set_mode(request: Request):
    body = await request.json()
    STATE.update(mode=body.get("mode", "normal"), times=body.get("times", 10**9), calls=0)
    return STATE


@app.get("/_calls")
def calls():
    return {"calls": STATE["calls"]}


def classify(text: str) -> dict:
    t = text.lower()
    if re.search(r"report|meeting|client|deploy|email the team|manager|invoice", t):
        category = "work"
    elif re.search(r"buy|groceries|pick up|post office|bank|pharmacy|shop", t):
        category = "errands"
    elif re.search(r"learn|course|read the|study|tutorial|practice", t):
        category = "learning"
    elif re.search(r"mom|dad|birthday|friend|call |family|gym|clean my room", t):
        category = "personal"
    else:
        category = "other"
    if re.search(r"urgent|asap|today|tomorrow|blocked|waiting on me", t):
        priority = "high"
    elif re.search(r"someday|maybe|nice to have|one day", t):
        priority = "low"
    else:
        priority = "normal"
    confidence = 0.9 if category != "other" else 0.3
    return {"category": category, "priority": priority, "confidence": confidence,
            "reason": f"Looks like a {category} task with {priority} urgency."}


def completion(content: str) -> dict:
    return {
        "id": "fake-1", "object": "chat.completion", "created": int(time.time()), "model": "fake-model",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
    }


@app.post("/v1/chat/completions")
async def chat(request: Request):
    STATE["calls"] += 1
    body = await request.json()
    messages = body["messages"]
    user_text = messages[-1]["content"]

    mode = STATE["mode"] if STATE["times"] > 0 else "normal"
    if STATE["times"] > 0:
        STATE["times"] -= 1

    if mode == "slow":
        await asyncio.sleep(5)
    if mode == "rate_limited":
        return JSONResponse(status_code=429, content={"error": {"message": "Rate limit"}},
                            headers={"Retry-After": "0"})
    if mode == "server_error":
        return JSONResponse(status_code=500, content={"error": {"message": "Boom"}})
    if mode == "unauthorized":
        return JSONResponse(status_code=401, content={"error": {"message": "Invalid API key"}})

    if "Reply with exactly the word: ready" in user_text:
        return completion("ready")

    # The real endpoint sends the task as JSON: {"task_text": "..."}.
    # On a repair call the last message is the repair note, so look back for the task.
    text = user_text
    for message in reversed(messages):
        if message["role"] == "user":
            try:
                text = json.loads(message["content"])["task_text"]
                break
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
    answer = classify(text)

    if mode == "fenced":
        return completion("Sure! Here's the JSON:\n```json\n" + json.dumps(answer) + "\n```")
    if mode == "bad_category":
        answer["category"] = "urgent-stuff"
    if mode == "not_json":
        return completion("I think this is probably a work task, quite urgent.")
    return completion(json.dumps(answer))
