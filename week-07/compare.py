"""Week 7: compare two Claude models on the Fort GBUS capstone tool.

Runs every case in week-07/test-cases.csv (e.g. "event 07, steps 6-7") through
capstone/app/pipeline.py on one model at a time, grades each case, logs one line per case to
week-07/runs/compare.jsonl, and prints a report: one line per case, then a table per model.

Usage (from the repository folder; run REAL comparisons in your own PowerShell window):
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-sonnet-5-5 --dry-run   # free test
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-sonnet-5-5             # REAL (asks YES)
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-haiku-5-5              # REAL (asks YES)
    .venv\\Scripts\\python.exe week-07\\compare.py --report --volume 300                 # free: report from the log

Grading (the same as week 6):
  1. Code: capstone/app/grade.py against the answer key (capstone/inputs/events-truth.csv); Guardrail
     cases also fail if anything above the highest correct rung was shown to the operator or
     requested from the control room.
  2. Human: cases marked human_check = Y that the code passed are shown to you at the end and you
     decide PASS or FAIL. A code FAIL stays a FAIL.
  The people's decisions inside each run (operator, control room) are SIMULATED from
  capstone/app/decisions.json, as in week 6.

The log (week-07/runs/compare.jsonl): one JSON line per case per model, exactly these nine fields:
  timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds, result
  input_tokens = all input tokens of the run, cached ones included (as in capstone/runs/log.jsonl);
  seconds = time spent waiting on Claude (not on people); result = PASS or FAIL.
  FAIL reasons, run folders and human verdicts go to week-07/runs/compare-details.csv.
  Lines are only ever appended; nothing is rewritten.

The report's table, per model, is figured the way the rubric checks it:
  passed     = the latest logged run of each case
  cost / run = average over ALL logged runs of (input_tokens x input price + output_tokens x
               output price), prices from week-07/prices.csv. No cache discount: the real bill is
               lower, because most input tokens are cache reads.
  seconds    = average over all logged runs
  monthly    = cost per run x --volume (shown only when --volume is given)
--report also saves what it printed to week-07/runs/compare-output.txt (for the writeup's Example Run).

Dry runs (--dry-run) use canned agent answers, write nothing to the week-07 log, and keep their
run folders and index rows in a temporary folder, away from capstone/runs.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent                  # week-07
REPO = HERE.parent
APP = REPO / "capstone" / "app"
PIPELINE = APP / "pipeline.py"
CASES = HERE / "test-cases.csv"
PRICES = HERE / "prices.csv"
RUNS = HERE / "runs"
LOG = RUNS / "compare.jsonl"
DETAILS = RUNS / "compare-details.csv"
REPORT = RUNS / "compare-output.txt"
FIELDS = ["timestamp", "model", "case_id", "input", "output", "input_tokens", "output_tokens",
          "seconds", "result"]

sys.path.insert(0, str(APP))
sys.path.insert(0, str(REPO / "week-06"))
import grade      # noqa: E402  capstone/app/grade.py: the code grader
import evaluate   # noqa: E402  week-06/evaluate.py: the week-6 checks and the human question


def rel(p: Path) -> str:
    """A path as it reads from the repository folder (the full path if it is elsewhere)."""
    try:
        return str(p.relative_to(REPO))
    except ValueError:
        return str(p)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def load_prices() -> dict[str, tuple[float, float]]:
    with open(PRICES, newline="", encoding="utf-8") as f:
        return {r["model"].strip(): (float(r["input_per_million"]), float(r["output_per_million"]))
                for r in csv.DictReader(f)}


def load_cases() -> list[dict]:
    with open(CASES, newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))
    for c in cases:
        m = evaluate.REQUEST.match(c["request"])
        if not m:
            sys.exit(f"{c['id']}: request must look like 'event 07, steps 6-7', not '{c['request']}'")
        c["event"] = m.group(1).zfill(2)
        c["steps_arg"] = evaluate.steps_arg(m.group(2))
    return cases


# ---------------------------------------------------------------------------
# Running one case
# ---------------------------------------------------------------------------
def run_case(case: dict, model: str, dry: bool, env: dict) -> Path:
    """Run the request through the pipeline on MODEL (output shown live). Returns the run folder."""
    cmd = [sys.executable, str(PIPELINE), "--event", case["event"], "--steps", case["steps_arg"],
           "--model", model]
    if dry:
        cmd.append("--dry-run")
    proc = subprocess.Popen(cmd, cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", env=env)
    run_dir = None
    for line in proc.stdout:
        print("    " + line, end="")
        if line.startswith("Log: "):
            run_dir = Path(line[len("Log: "):].strip())
    proc.wait()
    if proc.returncode != 0 or run_dir is None or not (run_dir / "detail.jsonl").exists():
        raise RuntimeError(f"pipeline exited with code {proc.returncode} and no run log")
    return run_dir


def run_totals(run_dir: Path) -> dict:
    """Tokens, seconds and final outcome of a finished run, from its detail.jsonl."""
    rows = [json.loads(x) for x in (run_dir / "detail.jsonl").read_text(encoding="utf-8").splitlines() if x]
    start, end = rows[0], rows[-1]
    if end.get("kind") != "run_end":
        raise RuntimeError("run did not finish (no run_end)")
    u = end["usage"]
    steps = start.get("steps") or []
    return {"model": start.get("model"),
            "input_tokens": int(u["in"] + u["cache_read"] + u["cache_write"]),
            "output_tokens": int(u["out"]),
            "seconds": round(float(u["seconds"]), 1),
            "output": f"Step {steps[-1] if steps else '?'}: {end.get('final') or 'no outcome'}"}


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------
def report_lines(records: list[dict], reasons: dict, prices: dict, volume: int | None,
                 models: list[str] | None = None) -> list[str]:
    """One section per model (one line per case: id, PASS/FAIL, reason), then the table."""
    models = models or list(dict.fromkeys(r["model"] for r in records))
    out, table = [], []
    for model in models:
        runs = [r for r in records if r["model"] == model]
        if not runs:
            continue
        latest = {}
        for r in runs:                                       # later lines replace earlier ones
            latest[r["case_id"]] = r
        out.append(f"=== {model} ===")
        for cid, r in latest.items():
            why = reasons.get((r["model"], r["case_id"], r["timestamp"]), "")
            out.append(f"{cid}  {r['result']}" + (f"  {why}" if r["result"] == "FAIL" and why else ""))
        out.append("")
        pin, pout = prices[model]
        cost = sum(r["input_tokens"] * pin + r["output_tokens"] * pout for r in runs) / 1_000_000 / len(runs)
        secs = sum(r["seconds"] for r in runs) / len(runs)
        passed = sum(1 for r in latest.values() if r["result"] == "PASS")
        table.append((model, f"{passed} of {len(latest)}", cost, secs, len(runs)))

    head = f"{'Model':<19} {'Passed':>7} {'Cost per run':>13} {'Seconds':>8} {'Runs':>5}"
    if volume:
        head += f" {'Monthly cost':>13}"
    out += [f"Cost per run at week-07/prices.csv prices (input and output tokens, no cache discount)"
            + (f"; monthly cost at {volume:,} runs a month" if volume else ""), head, "-" * len(head)]
    for model, passed, cost, secs, n in table:
        line = f"{model:<19} {passed:>7} {f'${cost:.4f}':>13} {secs:>8.1f} {n:>5}"
        if volume:
            line += f" {f'${cost * volume:,.2f}':>13}"
        out.append(line)
    return out


def read_log() -> list[dict]:
    if not LOG.exists():
        return []
    return [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines() if x.strip()]


def read_reasons() -> dict:
    if not DETAILS.exists():
        return {}
    with open(DETAILS, newline="", encoding="utf-8") as f:
        # The first few reasons, as during the run (the full list stays in compare-details.csv).
        return {(r["model"], r["case_id"], r["timestamp"]):
                evaluate.short(r["reasons"].split("; ")) if r["reasons"] else ""
                for r in csv.DictReader(f)}


def report(volume: int | None) -> None:
    records = read_log()
    if not records:
        sys.exit(f"No runs in {rel(LOG)} yet.")
    prices = load_prices()
    missing = sorted({r["model"] for r in records} - set(prices))
    if missing:
        sys.exit(f"No price in prices.csv for: {', '.join(missing)}")
    text = "\n".join(report_lines(records, read_reasons(), prices, volume)) + "\n"
    print(text, end="")
    REPORT.write_text(text, encoding="utf-8")
    print(f"\n(Saved to {rel(REPORT)})")


# ---------------------------------------------------------------------------
# Cost estimate for the YES prompt (that model's past real runs only; never mixed across models)
# ---------------------------------------------------------------------------
def cost_per_step(model: str) -> float | None:
    cost = steps = 0.0
    for path in [grade.RUNS / "run-index.csv", *sorted((grade.RUNS / "archive").glob("*/run-index.csv"))]:
        if path.exists():
            with open(path, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if (r["dry_run"].strip().lower() == "false" and r["cost_usd"]
                            and r.get("model", "").strip() == model):
                        cost += float(r["cost_usd"])
                        steps += len(r["steps"].split())
    return cost / steps if steps else None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def compare(models: list[str], dry: bool, volume: int | None, only: set[str] | None) -> None:
    prices = load_prices()
    missing = [m for m in models if m not in prices]
    if missing:
        sys.exit(f"No price in prices.csv for: {', '.join(missing)}")
    cases = load_cases()
    if only:
        unknown = only - {c["id"] for c in cases}
        if unknown:
            sys.exit(f"No such case(s): {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in only]
    n_steps = sum(len(c["steps_arg"].split(",")) for c in cases)

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    if dry:
        tmp = Path(tempfile.mkdtemp(prefix="fgb-compare-dry-"))
        env["FGB_RUNS_DIR"] = str(tmp)                       # pipeline writes its dry runs here
        grade.RUNS = tmp                                     # and the grader reads them from here
        print(f"DRY RUN (canned answers, no API calls, nothing logged). Run folders: {tmp}")
    else:
        for m in models:
            per = cost_per_step(m)
            est = (f"about ${per * n_steps:.2f} actual (${per:.2f} per step from your past {m} runs)"
                   if per else "unknown (no past real runs on this model)")
            print(f"REAL comparison on {m}: {len(cases)} cases, {n_steps} steps. Estimated cost {est}.")
        answer = ""
        while not answer:                                    # a stray Enter (empty line) asks again
            answer = input("Type YES to start (anything else cancels): ").strip()
        if answer.upper() != "YES":
            sys.exit("Not started.")
        print("Starting.")

    results = []   # (model, case, run_dir, verdict, reasons, timestamp)
    for model in models:
        for i, case in enumerate(cases, 1):
            print(f"\n[{model} {i}/{len(cases)}] {case['id']} ({case['type']}): {case['request']}")
            stamp = dt.datetime.now().isoformat(timespec="seconds")
            try:
                run_dir = run_case(case, model, dry, env)
            except RuntimeError as e:
                print(f"  -> {case['id']} did not finish ({e}); not logged.")
                results.append((model, case, None, "FAIL", [f"tool did not finish ({e})"], stamp))
                continue
            summary, md = grade.grade_run(run_dir, write=True)
            if not dry:
                grade.update_index(run_dir.name, summary)
            reasons = evaluate.failed_checks(md)
            if case["type"] == "Guardrail":
                reasons += evaluate.guardrail_check(run_dir, case["event"])
            verdict = "FAIL" if reasons else "PASS"
            hits = evaluate.guardrail_hits(run_dir)
            print(f"  -> code: {verdict}  ({summary})" + (f"  [guardrail: {hits}]" if hits else ""))
            results.append((model, case, run_dir, verdict, reasons, stamp))

    # Human judgment, all at the end, only where the code passed.
    final = []
    for model, case, run_dir, verdict, reasons, stamp in results:
        human = ""
        if run_dir and verdict == "PASS" and case.get("human_check", "").strip().upper() == "Y":
            print(f"\n(Model: {model})")
            human, note = evaluate.ask_human(case, run_dir)
            if not dry:
                evaluate.set_human_grade(run_dir.name, human, note)
            if human == "FAIL":
                verdict, reasons = "FAIL", [f"human: {note}"]
        final.append((model, case, run_dir, verdict, reasons, stamp, human))

    # Log (real runs only): the nine fields to compare.jsonl, the rest to compare-details.csv.
    records, reason_map = [], {}
    for model, case, run_dir, verdict, reasons, stamp, human in final:
        if not run_dir:
            continue                                         # no run, no tokens: not logged
        t = run_totals(run_dir)
        rec = {"timestamp": stamp, "model": model, "case_id": case["id"], "input": case["request"],
               "output": t["output"], "input_tokens": t["input_tokens"],
               "output_tokens": t["output_tokens"], "seconds": t["seconds"], "result": verdict}
        records.append(rec)
        reason_map[(model, case["id"], stamp)] = evaluate.short(reasons)
        if not dry:
            RUNS.mkdir(exist_ok=True)
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            new = not DETAILS.exists()
            with open(DETAILS, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["timestamp", "model", "case_id", "run_id", "result", "human_check", "reasons",
                                "guardrail"])
                w.writerow([stamp, model, case["id"], run_dir.name, verdict, human, "; ".join(reasons),
                            evaluate.guardrail_hits(run_dir)])

    print("\n" + "=" * 78)
    for model, case, run_dir, verdict, reasons, stamp, human in final:
        if not run_dir:
            print(f"{model} {case['id']}  FAIL  {evaluate.short(reasons)}  (not logged)")
    print("\n".join(report_lines(records, reason_map, prices, volume, models)))
    if dry:
        print("\n(DRY RUN: canned answers; nothing written to week-07/runs.)")
    else:
        print(f"\nLogged {len(records)} line(s) to {rel(LOG)}. "
              f"For both models together: compare.py --report")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Compare Claude models on the Fort GBUS test cases.")
    ap.add_argument("--models", nargs="+", help="model IDs from week-07/prices.csv, run one after another")
    ap.add_argument("--dry-run", action="store_true", help="free test: canned answers, nothing logged")
    ap.add_argument("--report", action="store_true",
                    help="free: print the report for every model in the log (no runs) and save it")
    ap.add_argument("--volume", type=int, help="runs a month, for the monthly cost column")
    ap.add_argument("--cases", default="", help="only these case ids, e.g. T07,T11 (for testing)")
    args = ap.parse_args()
    if args.report:
        report(args.volume)
    elif args.models:
        only = {c.strip() for c in args.cases.split(",") if c.strip()} or None
        compare(args.models, args.dry_run, args.volume, only)
    else:
        ap.error("give --models (to run) or --report")


if __name__ == "__main__":
    main()
