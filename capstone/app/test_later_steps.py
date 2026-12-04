r"""Test that later steps keep being told about earlier changes. No API calls.

Run:  .venv\Scripts\python.exe capstone\app\test_later_steps.py
"""

import sys

import later_steps as L

failures = []


def check(cond, label):
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        failures.append(label)


# Event 10: the jammer fails at 15:31:00 (H-06); steps are 30 s apart from 15:30:00.
t = [f"2026-12-05 15:{m}" for m in ("30:00", "30:30", "31:00", "31:30", "32:00", "32:30", "33:00")]
for step in range(3, 8):
    text = L.update_text("10", t[0], t[step - 2], t[step - 1])
    check("D-JAM: operational -> down" in text, f"event 10 step {step}: analyst told the jammer is down")
    check("C-0" not in text, f"event 10 step {step}: analyst gets no control-room information")
safety = L.update_text("10", t[0], t[5], t[6], control_room=True)
check("C-06" in safety and "C-07" in safety, "event 10 step 7: safety agent told C-06 and C-07")
check("operational -> down" not in L.update_text("10", t[0], t[0], t[1]), "event 10 step 2: no change before it happens")
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
