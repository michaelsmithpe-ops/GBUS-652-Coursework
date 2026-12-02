"""Compare Claude models on the Ridgeway test orders.

Runs every row of test-cases.csv (this folder) through orders.py on each model
named with --models, checks each result in code, appends one JSON line per
case to runs/compare.jsonl (this folder), and ends with a cost/speed table per
model. Prices come from week-07/prices.csv.

A case PASSES only when:
  - the order lines match expected_lines exactly (same SKUs and quantities,
    in any order), and
  - needs_person matches (yes = true, no = false).

Example:
    .venv\\Scripts\\python.exe week-07\\ridgeway\\compare.py --models claude-sonnet-5 claude-haiku-5-5
    .venv\\Scripts\\python.exe week-07\\ridgeway\\compare.py --models claude-haiku-5-5 --volume 6000

Every case is a real (paid) API call.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import anthropic

import orders

HERE = Path(__file__).resolve().parent          # week-07/ridgeway
TEST_CASES = HERE / "test-cases.csv"
PRICES = HERE.parent / "prices.csv"             # week-07/prices.csv (shared with the capstone comparison)
RUNS_DIR = HERE / "runs"
LOG = RUNS_DIR / "compare.jsonl"


def load_prices() -> dict:
    with PRICES.open(encoding="utf-8", newline="") as f:
        return {
            row["model"].strip(): (float(row["input_per_million"]),
                                   float(row["output_per_million"]))
            for row in csv.DictReader(f)
        }


def load_cases() -> list:
    with TEST_CASES.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def parse_expected(text: str) -> Counter:
    """'CT-16:2|LD-HC:2' -> Counter({('CT-16', 2): 1, ('LD-HC', 2): 1})"""
    lines = Counter()
    for part in (text or "").split("|"):
        part = part.strip()
        if part:
            sku, qty = part.split(":")
            lines[(sku.strip(), int(qty))] += 1
    return lines


def parse_quantity(value):
    """Accept 2, 2.0 or "2" as 2; anything else stays as-is (and won't match)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return value


def fmt_lines(lines: Counter) -> str:
    items = sorted(lines.elements(), key=lambda x: (x[0], str(x[1])))
    return ", ".join(f"{sku}:{qty}" for sku, qty in items) or "(none)"


def check(reply: str, case: dict) -> tuple:
    """Return (PASS or FAIL, reason). Reason is empty for a PASS."""
    try:
        data = json.loads(orders.strip_code_fence(reply))
    except json.JSONDecodeError:
        return "FAIL", "reply is not valid JSON"
    if not isinstance(data, dict):
        return "FAIL", "reply is not a JSON object"

    reasons = []

    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list):
        reasons.append('"lines" is missing or not a list')
    else:
        got = Counter()
        for line in raw_lines:
            if not isinstance(line, dict):
                reasons.append(f"bad line {line!r}")
                continue
            got[(str(line.get("sku", "")).strip(), parse_quantity(line.get("quantity")))] += 1
        expected = parse_expected(case["expected_lines"])
        if got != expected:
            missing = expected - got
            extra = got - expected
            detail = []
            if missing:
                detail.append(f"missing {fmt_lines(missing)}")
            if extra:
                detail.append(f"extra {fmt_lines(extra)}")
            reasons.append("lines: " + "; ".join(detail)
                           + f" (expected {fmt_lines(expected)}, got {fmt_lines(got)})")

    want = case["needs_person"].strip().lower() == "yes"
    got_np = data.get("needs_person")
    if not isinstance(got_np, bool):
        reasons.append(f"needs_person is {got_np!r}, not true/false")
    elif got_np != want:
        reasons.append(f"needs_person: expected {str(want).lower()}, got {str(got_np).lower()}")

    return ("FAIL", "; ".join(reasons)) if reasons else ("PASS", "")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Compare Claude models on the Ridgeway test orders.")
    parser.add_argument("--models", nargs="+", required=True,
                        help="one or more model IDs (each must be in prices.csv)")
    parser.add_argument("--volume", type=int, default=6000,
                        help="orders a month, for the monthly cost (default 6000)")
    args = parser.parse_args()

    prices = load_prices()
    unknown = [m for m in args.models if m not in prices]
    if unknown:
        sys.exit(f"No price in prices.csv for: {', '.join(unknown)}")

    cases = load_cases()
    RUNS_DIR.mkdir(exist_ok=True)
    client = orders.make_client()
    summary = []

    for model in args.models:
        in_price, out_price = prices[model]
        print(f"\n=== {model} ===")
        passed = 0
        costs, times = [], []

        for case in cases:
            message = orders.user_message(case["from"], case["email"])
            try:
                r = orders.read_order(client, case["from"], case["email"], model)
            except anthropic.APIError as e:
                # No reply: counts as a FAIL, is not logged, and is left out of the averages.
                print(f"{case['id']}  FAIL  API error: {type(e).__name__}: {e}")
                continue

            result, reason = check(r["reply"], case)
            if r["refused"]:
                result, reason = "FAIL", "model refused (stop_reason: refusal)"
            if result == "PASS":
                passed += 1

            cost = (r["input_tokens"] * in_price + r["output_tokens"] * out_price) / 1_000_000
            costs.append(cost)
            times.append(r["seconds"])

            record = {
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "model": model,
                "case_id": case["id"],
                "input": message,
                "output": r["reply"],
                "input_tokens": r["input_tokens"],
                "output_tokens": r["output_tokens"],
                "seconds": round(r["seconds"], 2),
                "result": result,
            }
            with LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

            print(f"{case['id']}  {result}" + (f"  {reason}" if reason else ""))

        avg_cost = sum(costs) / len(costs) if costs else 0.0
        avg_secs = sum(times) / len(times) if times else 0.0
        summary.append((model, passed, len(cases), avg_cost, avg_secs, avg_cost * args.volume))

    print(f"\nMonthly cost at {args.volume:,} orders a month")
    header = f"{'Model':<20} {'Passed':>8} {'Avg cost/order':>15} {'Avg seconds':>12} {'Monthly cost':>13}"
    print(header)
    print("-" * len(header))
    for model, passed, total, avg_cost, avg_secs, monthly in summary:
        print(f"{model:<20} {f'{passed} of {total}':>8} {f'${avg_cost:.5f}':>15} "
              f"{avg_secs:>12.2f} {f'${monthly:,.2f}':>13}")
    print(f"\nLog: {LOG}")


if __name__ == "__main__":
    main()
