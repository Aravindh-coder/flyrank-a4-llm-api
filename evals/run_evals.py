"""Run the eval set through the real endpoint and score it.

Usage (with the API running on localhost:8000):
    python evals/run_evals.py                  # print the score
    python evals/run_evals.py --update-readme  # also write it into README.md

On OpenRouter's free tier this costs 8 of your 50 daily requests per run.
"""
import argparse
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = os.getenv("EVAL_API_URL", "http://localhost:8000")


def call(text: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"{API}/tasks/triage", data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "evals" / "cases.json"))
    parser.add_argument("--update-readme", action="store_true")
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text())
    rows, cat_ok, pri_ok = [], 0, 0
    for case in cases:
        status, body = call(case["text"])
        got_cat, got_pri = body.get("category"), body.get("priority")
        c = got_cat == case["expected"]["category"]
        p = got_pri == case["expected"]["priority"]
        cat_ok += c
        pri_ok += p
        rows.append((case, status, got_cat, got_pri, body.get("confidence"), c, p))
        mark = "PASS" if c else "FAIL"
        print(f"[{mark}] #{case['id']:>2}  expected {case['expected']['category']}/{case['expected']['priority']}"
              f"  got {got_cat}/{got_pri}  (HTTP {status})  {case['text'][:50]}")

    n = len(cases)
    from src.llm import config  # noqa: E402  (reads .env)
    from src.llm.prompts import PROMPT_VERSION  # noqa: E402
    summary = (f"**{cat_ok}/{n} on `category`** (the key field) and {pri_ok}/{n} on `priority` · "
               f"prompt `{PROMPT_VERSION}` · model `{config.model()}` · {date.today().isoformat()}")
    print("\n" + re.sub(r"[*`]", "", summary))

    table = ["| # | Task | Expected | Got | Category |", "|---|---|---|---|---|"]
    for case, status, got_cat, got_pri, conf, c, p in rows:
        table.append(f"| {case['id']} | {case['text']} | {case['expected']['category']} / "
                     f"{case['expected']['priority']} | {got_cat} / {got_pri} | {'✅' if c else '❌'} |")
    result_md = summary + "\n\n" + "\n".join(table)
    (ROOT / "evals" / "results.md").write_text(f"# Eval results\n\n{result_md}\n")

    if args.update_readme:
        readme = ROOT / "README.md"
        text = readme.read_text()
        from evals.cost_estimate import estimate  # noqa: E402
        text = re.sub(r"(<!-- EVAL:START -->).*?(<!-- EVAL:END -->)",
                      lambda m: f"{m.group(1)}\n{result_md}\n{m.group(2)}", text, flags=re.S)
        text = re.sub(r"(<!-- COST:START -->).*?(<!-- COST:END -->)",
                      lambda m: f"{m.group(1)}\n{estimate()}\n{m.group(2)}", text, flags=re.S)
        readme.write_text(text)
        print("README.md updated.")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    main()
