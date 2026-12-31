"""Estimate what this endpoint would cost at scale, from the real token counts in logs/llm_calls.jsonl.

Usage:  python evals/cost_estimate.py [--input-price 0.15] [--output-price 0.60] [--per-day 10000]
Prices are US dollars per 1 million tokens. On Ollama or OpenRouter's free models
the real cost is $0; the prices show what a paid model would cost.
"""
import argparse
import json
from pathlib import Path

LOG = Path(__file__).resolve().parents[1] / "logs" / "llm_calls.jsonl"


def estimate(input_price: float = 0.15, output_price: float = 0.60, per_day: int = 10_000) -> str:
    if not LOG.exists():
        return "No calls logged yet."
    calls = [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()]
    ok = [c for c in calls if c.get("status") == "ok" and c.get("input_tokens") is not None]
    if not ok:
        return "No successful calls logged yet."
    avg_in = sum(c["input_tokens"] for c in ok) / len(ok)
    avg_out = sum(c["output_tokens"] for c in ok) / len(ok)
    repair_share = sum(1 for c in ok if c.get("repair")) / len(ok)
    per_call = (avg_in * input_price + avg_out * output_price) / 1_000_000
    return (
        f"One real cost-log line:\n\n```json\n{json.dumps(ok[-1])}\n```\n\n"
        f"Average over {len(ok)} calls: **{avg_in:.0f} input tokens + {avg_out:.0f} output tokens**; "
        f"{repair_share:.0%} of calls were repair calls.\n\n"
        f"**Estimate for {per_day:,} requests a day:** my model is free (cost $0), but on a paid model at "
        f"${input_price} per million input tokens and ${output_price} per million output tokens, that is "
        f"about **${per_call * per_day:.2f} a day** (${per_call:.6f} per request). "
        + ("Input tokens are the bigger share of the cost, because the whole system prompt with its "
           "examples is sent on every call."
           if avg_in * input_price >= avg_out * output_price else
           "Output tokens are the bigger share of the cost.")
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-price", type=float, default=0.15)
    parser.add_argument("--output-price", type=float, default=0.60)
    parser.add_argument("--per-day", type=int, default=10_000)
    a = parser.parse_args()
    print(estimate(a.input_price, a.output_price, a.per_day))
