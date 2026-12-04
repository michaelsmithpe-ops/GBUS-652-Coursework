"""Smoke-test the viewer page for every event, both views, first and last moment. No API calls.

Run:  .venv\\Scripts\\python.exe capstone\\app\\test_viewer.py
"""

import csv
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

PAGE = str(Path(__file__).resolve().parent / "viewer.py")
RUNS = Path(__file__).resolve().parent.parent / "runs"
problems, checked = [], 0


def times_of(event: str, source: str) -> list[str]:
    with open(RUNS.parent / "inputs" / source, newline="", encoding="utf-8") as f:
        return sorted({r["Timestamp"] for r in csv.DictReader(f) if r["Event ID"] == event})


# Events that have a real (non-dry) saved run: the page MUST offer a replay for them.
expect_runs = set()
if (RUNS / "run-index.csv").exists():
    with open(RUNS / "run-index.csv", newline="", encoding="utf-8") as f:
        expect_runs = {r["event"].strip().zfill(2) for r in csv.DictReader(f)
                       if r["dry_run"].strip().lower() == "false" and (RUNS / r["run_id"]).exists()}

for view in ("Operator", "Control room"):
    for event in [f"{i:02d}" for i in range(1, 12)]:
        at = AppTest.from_file(PAGE, default_timeout=60).run()
        at.radio[0].set_value(view).run()
        at.selectbox(key="event").select(event).run()
        banner = lambda: next(m.value for m in at.markdown if m.value.startswith("## FORT GBUS"))  # noqa: E731
        if "Step 0 of 7 · Threat Level: NONE · Rung: 0" not in banner():
            problems.append(f"{view} / event {event}: does not start at Step 0 ({banner()})")
        if any(c.key == "incl-dry" for c in at.checkbox):
            problems.append(f"{view} / event {event}: 'Include dry runs' still shown")
        for n in (1, 7):
            at.select_slider[0].set_value(times_of(event, "events.csv")[n - 1]).run()
            checked += 1
            if at.exception:
                problems.append(f"{view} / event {event} / step {n}: {at.exception[0].message}")
            elif f"Step {n} of 7" not in banner():
                problems.append(f"{view} / event {event}: step {n} not shown ({banner()})")
        replay = [s for s in at.selectbox if s.key == "replay-run"]
        has_replay = bool(replay) and len(replay[0].options) > 1
        if event in expect_runs and not has_replay:
            problems.append(f"{view} / event {event}: saved run in run-index.csv but no replay offered")
        if has_replay:                                                      # a saved run exists
            at.selectbox(key="replay-run").select_index(1).run()
            run_id = at.selectbox(key="replay-run").value
            first = (RUNS / run_id / "detail.jsonl").read_text(encoding="utf-8").split("\n", 1)[0]
            source = "events.csv" if '"v2-30s"' in first else "events-v1.csv"
            at.select_slider[0].set_value(times_of(event, source)[-1]).run()
            checked += 1
            text = " ".join(m.value for m in at.markdown)
            if at.exception:
                problems.append(f"{view} / event {event} / saved run: {at.exception[0].message}")
            elif "Operator" not in text:
                problems.append(f"{view} / event {event} / saved run: decision chain not shown")
            infos = " ".join(w.value for w in at.warning)
            if view == "Operator" and "C-0" in infos:
                problems.append(f"Operator view / event {event}: CONTROL-ROOM INFO LEAKED")
            if view == "Operator" and ("Safer alternative" in text or "Safety agent" in infos):
                problems.append(f"Operator view / event {event}: SAFETY ADVICE LEAKED")
            if "RUNG" not in text and "DO NOT ENGAGE" not in text:
                problems.append(f"{view} / event {event} / saved run: no quick RUNG label")
            if "Analyst's recommendation" not in " ".join(i.value for i in at.info):
                problems.append(f"{view} / event {event} / saved run: analyst label missing")
            print(f"  saved run shown for event {event} ({view} view)")

print(f"{checked} page states checked; {len(problems)} problems")
for p in problems:
    print("  PROBLEM:", p)
sys.exit(1 if problems else 0)
