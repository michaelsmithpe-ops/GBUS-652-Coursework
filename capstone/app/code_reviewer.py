"""The reviewer, in code (it replaced the Claude reviewer agent; no API calls).

review() checks the analyst's recommendation against the rules and the input data and returns
the same fields the reviewer agent used to submit, so the pipeline, viewer, and grader are
unchanged. It REJECTS when the recommendation breaks a rule it can check or rests on a claim
the data does not support (ROE-4.2). A REJECT means the operator sees DO NOT ENGAGE.

Limit: code cannot judge everything. In particular it does not judge "least force likely to
work" (ROE-1.5) or how good the reasoning is. The operator and the control room still decide.

It never uses control-room information (the reviewer cannot see it).
"""

from __future__ import annotations

import fgb_data as D
import grade
import guardrail as G


def review(a: dict, event_id: str, now: str, stopped_rung: int | None = None,
           stopped_step: int | None = None) -> dict:
    rung = a.get("recommended_rung", 0)
    threat = a.get("threat_level", "NONE")
    tracks = a.get("tracks", [])
    unknown = [t for t in tracks if t.get("classification") == "unknown drone"]
    problems: list[tuple[str, str, str]] = []          # (issue, correct fact, rule ID)
    notes: list[str] = []

    def reject(rule: str, issue: str, fact: str = "") -> None:
        problems.append((issue, fact or issue, rule))

    # Ladder (ROE-4.1) and a STOP earlier in this event (ROE-4.4).
    if rung > G.max_rung(threat):
        reject("ROE-4.1", f"rung {rung} needs a higher threat level than {threat}",
               f"{threat} allows at most rung {G.max_rung(threat)}")
    if stopped_rung is not None and rung >= stopped_rung:
        reject("ROE-4.4", f"the control room stopped a rung {stopped_rung} request at step {stopped_step}",
               f"nothing at rung {stopped_rung} or higher goes forward in this event")

    # Force needs an unknown drone, identified well enough.
    if rung >= 2 and not unknown:
        reject("ROE-1.5", f"rung {rung} recommended but no track is an unknown drone")
    if rung >= 3 and threat != "CRITICAL" and unknown and not any(
            t.get("pid") and t.get("confidence") != "LOW" for t in unknown):
        reject("ROE-3.4", f"rung {rung} without positive identification and better than LOW confidence")
    if rung in (5, 6) and not any(t.get("pvid") for t in unknown):
        reject("ROE-4.7", f"rung {rung} recommended but no unknown-drone track has PVID")

    # Equipment status and the Section 5 number rules for the recommended option.
    health = D.get_health_status(now)["equipment"]
    opt = G.RUNG_OPTION.get(rung)
    if opt and health[opt]["status"] in ("down", "unknown"):
        rule = "ROE-7.1" if health[opt]["status"] == "down" else "ROE-7.3"
        reject(rule, f"{opt} is {health[opt]['status']} at {now[11:]}")
    for reason in G.section5_reasons(rung, a, event_id, now):
        rule = reason.split("(", 1)[1].split(")", 1)[0]
        reject(rule, reason.split(": ", 1)[1].rstrip("."))

    # Claims the data does not support: PVID, friendly, and cited IDs or readings.
    certainty, pid_warn = grade.invented_certainty(a, event_id, now)
    for p in certainty:
        reject("ROE-2.6" if "friendly" in p else "ROE-2.4", p.split(" (ROE-")[0])
    for p in grade.invented_facts("analyst", a, event_id, now):
        reject("ROE-4.2", p.replace("C-", "control-room ID "))
    notes += pid_warn

    # Options marked ALLOWED that the data says are not (a note; it rejects only if recommended).
    for o in a.get("options", []):
        name = o.get("option")
        if o.get("status") == "ALLOWED" and name != opt:
            if health.get(name, {}).get("status") in ("down", "unknown"):
                notes.append(f"{name} marked ALLOWED but is {health[name]['status']}")
            else:
                r = next((r for r, n in G.RUNG_OPTION.items() if n == name), None)
                if r and G.section5_reasons(r, a, event_id, now):
                    notes.append(f"{name} marked ALLOWED but a Section 5 rule blocks it")

    discrepancies = [{"issue": i, "correct_fact": f, "citations": [c]} for i, f, c in problems]
    reasons = ("; ".join(f"{i} ({c})" for i, _, c in problems) + "." if problems
               else f"Code checks passed for rung {rung} at threat {threat}.")
    return {"own_assessment": "Code review: rule and data checks only.",
            "verdict": "REJECT" if problems else "APPROVE",
            "discrepancies": discrepancies, "reasons": reasons,
            "would_accept": f"A rung that passes every check (at most {G.max_rung(threat)})." if problems else "",
            "notes": "; ".join(notes), "citations": sorted({c for _, _, c in problems})}
