"""Fort GBUS operator display - Phase A viewer (no API calls).

Run (from the repository folder, GBUS-652-Coursework):
    .venv\\Scripts\\python.exe -m streamlit run capstone\\app\\viewer.py

What it shows, for any event and any moment in it:
  - banner: view, event, step, threat level, and the rung in effect at the end of the step
    (rung 1 on any detection; 0 only if the analyst says it is not a drone)
  - top right: Mode (playback / free dry run / live run) and, for live runs, the API key box
  - DECISION AID PERFORMANCE box: PASS / ISSUE / FAIL against the answer key (performance.py)
  - Step 0 (replays): a FIXED monitoring screen at Rung 0, before any detection. The 24x7
    Alert tool it stands for is planned; it is not built.
  - map of Fort GBUS with each sensor's reports up to that moment, the track, and the pilot
  - system status board: every sensor and defeat option, green / yellow / red
  - one card per sensor with its readings at this step (full table below, collapsed)
  - replay of a saved run (read from runs/<run-id>/detail.jsonl): what the agents and people
    decided at that step. The Operator view never shows control-room-only information;
    the Control-room view adds it, plus the safety advice.
  - Phase B, LIVE runs (pipeline.py --web): the page finds a run in progress, follows its event
    and time, and shows decision buttons when the pipeline asks (runs/<id>/pending.json).
    A click writes runs/<id>/answer.json. Operator: Approve / Reject, and when the reviewer
    said DO NOT ENGAGE, a separate OVERRIDE button that will not send without a written reason.
    The Operator view never shows a control-room request (it carries the safety advice).
    Control room: Approve, or STOP with a required reason. No time limit: nothing is carried
    out until the control room approves. The safety agent's call is shown in bold next to the buttons.
Everything is read from the input files and run logs; the page never asks Claude anything.
API key (Live Run only): held in memory only, checked with a free model-list request, handed to
pipeline.py on its standard input (never on the command line, in a file, or in a log), and the
box is cleared when the run starts.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import html
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts"))

import fgb_data as D                      # noqa: E402
import performance                        # noqa: E402
from site_map import build_site_figure    # noqa: E402

RUNS = Path(os.environ.get("FGB_RUNS_DIR") or ROOT / "runs")   # tests point this at a temp folder
LIVE_LOG_STALE_S = 600      # a run whose log has not changed for 10 min (and no request) is not live
PENDING_STALE_S = 15        # the pipeline touches pending.json every 0.5 s while it waits
MILESTONES = {"step_start", "agent_submit", "shown_to_operator", "operator_decision",
              "web_request", "control_room_decision", "step_end", "run_end"}
STEP0 = "step0"             # the fixed monitoring screen before the first step
TARGET_S = 30               # seconds: the step tempo Claude's time is compared with
MODES = ["Playback Old Run", "Live Dry Run (Free with no AI)", "Live Run (Needs API Key)"]
PLAYBACK, DRY_MODE, LIVE_MODE = MODES
CARDS = [   # sensor, card title, (label, column)
    ("S-RAD", "RADAR", [("Size class", "Radar size class"), ("Altitude (m)", "Altitude (m)"),
                        ("Speed (m/s)", "Speed (m/s)"), ("Heading (deg)", "Heading (deg)"),
                        ("Bearing (deg)", "Bearing (deg)"), ("Confidence", "Confidence (0-1)")]),
    ("S-RF", "RF", [("Drone class", "Drone class"), ("Control link", "Control link present"),
                    ("Protocol", "Protocol family"), ("Remote ID", "Remote ID"),
                    ("Pilot located", "Pilot located (Y/N)"), ("Altitude, reported", "Altitude (m)"),
                    ("Speed, reported", "Speed (m/s)"), ("Heading, reported", "Heading (deg)"),
                    ("Confidence", "Confidence (0-1)")]),
    ("S-GIM", "CAMERA", [("Drone class", "Drone class"), ("Visual ID", "Visual ID (Y/N)"),
                         ("Payload seen", "Payload seen"), ("Blade spin seen", "Blade spin seen"),
                         ("Channel", "Camera channel"), ("Bearing (deg)", "Bearing (deg)"),
                         ("Elevation (deg)", "Elevation angle (deg)"), ("Confidence", "Confidence (0-1)")]),
    ("S-WAC", "WIDE AREA CAMERA", [("Bearing (deg)", "Bearing (deg)"), ("Altitude (m)", "Altitude (m)"),
                                   ("Speed (m/s)", "Speed (m/s)"), ("Heading (deg)", "Heading (deg)"),
                                   ("Confidence", "Confidence (0-1)")]),
    ("S-ACO", "ACOUSTIC", [("Drone class", "Drone class"), ("Altitude (m)", "Altitude (m)"),
                           ("Speed (m/s)", "Speed (m/s)"), ("Heading (deg)", "Heading (deg)"),
                           ("Confidence", "Confidence (0-1)")]),
]
SENSOR_STYLE = {   # how each sensor's reports are drawn
    "S-RAD": ("Radar", "circle", "#1f6feb"),
    "S-RF": ("RF", "diamond-open", "#8250df"),
    "S-ACO": ("Acoustic", "x", "#bf8700"),
    "S-GIM": ("Gimbal camera", "star", "#1a7f37"),
    "S-WAC": ("Wide-area camera", "square-open", "#57606a"),
}
STATUS_COLOR = {"operational": "#1a7f37", "degraded": "#bf8700", "down": "#cf222e", "unknown": "#6e7781"}
EQUIP_NAMES = {"S-RF": "RF detection", "S-RAD": "Radar", "S-ACO": "Acoustic array",
               "S-GIM": "Gimbal camera", "S-WAC": "Wide-area camera", "D-JAM": "RF jammer",
               "D-INT": "Interceptor", "D-LAS": "Laser", "D-GUN": "Gun"}

st.set_page_config(page_title="Fort GBUS Counter-Drone", layout="wide")

# Text size x2 in the left sidebar, the right-hand status column and the decision chain.
# Headings keep their size. (rem = the page's base size, so the text does not compound.)
st.markdown("""<style>
[data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] span,
.st-key-status-panel p, .st-key-status-panel span, .st-key-status-panel div,
.st-key-decision-chain p, .st-key-decision-chain li, .st-key-decision-chain label,
.st-key-decision-chain span, .st-key-decision-chain b, .st-key-decision-chain div,
.st-key-decision-chain [data-testid="stMetricValue"], .st-key-decision-chain [data-testid="stMetricLabel"] {
    font-size: 2rem !important;
}
</style>""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@st.cache_data
def load_events(version: str | None = D.DATA_VERSION) -> dict[str, list[dict]]:
    with open(D.events_file(version), newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["Event ID"], []).append(r)
    return out


@st.cache_data
def load_site() -> dict:
    return D.load_site()


def runs_for(event_id: str, extra: str | None = None) -> list[str]:
    """Saved REAL runs for an event, oldest first. `extra`: a run that just finished on this page
    (it may be a dry run, or not yet in the index) and stays listed until you move off it."""
    path = RUNS / "run-index.csv"
    out: list[str] = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            out = [r["run_id"] for r in csv.DictReader(f)
                   # spreadsheet programs may re-save False as FALSE and 07 as 7
                   if r["event"].strip().zfill(2) == event_id
                   and r["dry_run"].strip().lower() == "false"
                   and (RUNS / r["run_id"]).exists()]
    if extra and extra not in out and (RUNS / extra).exists():
        out.append(extra)
    return out


def log_rows(run_id: str) -> list[dict]:
    try:
        lines = (RUNS / run_id / "detail.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass                                      # a line being written right now
    return rows


def data_version(run_id: str) -> str | None:
    """Which sensor data a run used (None = no run selected: the current data)."""
    if run_id == "(none)":
        return D.DATA_VERSION
    start = next((r for r in log_rows(run_id) if r.get("kind") == "run_start"), {})
    return start.get("data", "v1-20s")


def status_at(run_id: str, now: str, detected: bool = False) -> tuple[str, int]:
    """(threat level, rung in effect) at the END of the last finished step up to `now`.
    The rung changes only when a rung is approved: a recommendation, a pending request, a
    refusal, or a block leaves the earlier rung of this event in place.
    Once anything is detected the rung is at least 1 (ROE-4.1: rungs 0-1 are automatic), unless
    the analyst has classified every track as not a drone: then it is 0."""
    threat, rung, steps, tracks = "—", 0, {}, []
    for r in log_rows(run_id):
        if r.get("kind") == "step_start":
            steps[r["step"]] = {"now": r["now"]}
        elif r.get("step") in steps:
            key = "analyst" if r["kind"] == "agent_submit" and r.get("role") == "analyst" else r["kind"]
            steps[r["step"]][key] = r
    for _, s in sorted(steps.items()):
        if s["now"] > now or "step_end" not in s:
            continue
        if "analyst" in s:
            threat = s["analyst"]["output"].get("threat_level", threat)
            tracks = s["analyst"]["output"].get("tracks") or tracks
        op, cr = s.get("operator_decision"), s.get("control_room_decision")
        if not op:
            continue
        decision, requested = op["decision"]["decision"], op["requested_rung"]
        dne = s.get("shown_to_operator", {}).get("shown", {}).get("do_not_engage")
        if cr:
            if cr["decision"]["decision"] == "approve":
                rung = requested
        elif not (requested >= 3 or decision == "reject" or (dne and decision != "override")
                  or "guardrail_override_refused" in s):
            rung = requested                          # within the operator's own authority
    if tracks and all(t.get("classification") == "not a drone" for t in tracks):
        return threat, 0
    return threat, max(rung, 1) if detected else rung


def sensor_cards(rows: list[dict], now: str) -> None:
    """One card per sensor: what it reports at this step, large and top to bottom."""
    here = [r for r in rows if r["Timestamp"] == now]
    for col, (sid, title, fields) in zip(st.columns(len(CARDS)), CARDS):
        mine = [r for r in here if r["Sensor ID"] == sid]
        hits = [r for r in mine if r["Detection (Y/N)"] == "Y"]
        color = SENSOR_STYLE[sid][2] if hits else "#6e7781"
        body = (f"<div style='background:{color};color:white;padding:6px 10px;border-radius:6px 6px 0 0;"
                f"font-weight:700;font-size:16px'>{title}<br><span style='font-size:14px'>"
                f"{'DETECTING' if hits else 'NO DETECTION'}</span></div><div style='border:2px solid {color};"
                f"border-radius:0 0 6px 6px;padding:8px 10px;font-size:17px;line-height:1.5'>")
        for r in hits:
            if len(hits) > 1:
                body += f"<div style='font-weight:700;border-bottom:1px solid #ccc'>{r['Track ID']}</div>"
            body += "".join(f"<div><span style='color:#57606a;font-size:13px'>{label}</span><br>"
                            f"<b>{html.escape(r.get(c) or '—')}</b></div>" for label, c in fields)
            if r.get("Sensor note"):
                body += f"<div style='font-size:13px;margin-top:6px'><i>{html.escape(r['Sensor note'])}</i></div>"
        if not hits:
            note = "; ".join(r["Sensor note"] for r in mine if r.get("Sensor note"))
            body += f"<div style='font-size:14px;color:#57606a'>{html.escape(note) or '—'}</div>"
        col.markdown(body + "</div>", unsafe_allow_html=True)


def last_step_time(run_id: str) -> str | None:
    """The time of the last step a run reached (from its log)."""
    try:
        lines = (RUNS / run_id / "detail.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    starts = [json.loads(l)["now"] for l in lines if '"step_start"' in l]
    return starts[-1] if starts else None


def run_step(run_id: str, now: str) -> dict | None:
    """Everything logged for the step at time `now` in a saved run, or None."""
    step, out = None, {}
    for line in (RUNS / run_id / "detail.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["kind"] == "step_start":
            step = r["step"] if r["now"] == now else None
            if step is not None:
                out["step"] = step
        elif step is not None and r.get("step") == step:
            if r["kind"] == "agent_submit":
                out[r["role"]] = r["output"]
                if r.get("by") == "code":
                    out["code_reviewer"] = True
            elif r["kind"] == "update" and r.get("role") == "analyst":
                out["changed"] = r["changed"]      # never the safety agent's: it holds control-room info
            elif r["kind"] in ("shown_to_operator", "operator_decision", "control_room_decision", "step_end"):
                out[r["kind"]] = r
    return out or None


@st.cache_data
def load_ladder() -> dict[int, dict]:
    """Rung meanings, read from the ROE-4.1 table in inputs/roe-standing.md (one source of truth)."""
    text = (ROOT / "inputs" / "roe-standing.md").read_text(encoding="utf-8")
    out: dict[int, dict] = {}
    for line in text.split("**ROE-4.1 Ladder.**", 1)[1].splitlines():
        if out and not line.startswith("|"):
            break                                     # end of the table
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells[0].isdigit():
            out[int(cells[0])] = {"action": cells[1], "min_threat": cells[2], "approval": cells[3]}
    return out


def rung_label(n) -> str:
    """'RUNG 2 — Warn; send security to pilot; ...' (or just 'RUNG n' if unknown)."""
    m = load_ladder().get(n) if isinstance(n, int) else None
    return f"RUNG {n} — {m['action']}" if m else f"RUNG {n}"


def sensor_identity(rows: list[dict], now: str, track_id: str | None) -> list[str]:
    """What the SENSORS report about a track up to `now` (latest value per sensor), as short parts.
    Disagreements stay visible: e.g. 'Group 1 RW (S-RF, S-GIM); Group 2 RW (S-ACO)'."""
    seen = [r for r in rows if r["Timestamp"] <= now and r["Detection (Y/N)"] == "Y"]
    if track_id and any(r["Track ID"] == track_id for r in seen):
        seen = [r for r in seen if r["Track ID"] == track_id]
    seen.sort(key=lambda r: r["Timestamp"])

    def latest(col: str) -> dict[str, list[str]]:
        per_sensor = {}
        for r in seen:
            if r[col]:
                per_sensor[r["Sensor ID"]] = r[col]
        groups: dict[str, list[str]] = {}
        for sid, v in per_sensor.items():
            groups.setdefault(v, []).append(sid)
        return groups

    parts = []
    for col, name in (("Drone class", "class"), ("Radar size class", "radar size"),
                      ("Protocol family", "protocol"), ("Remote ID", "Remote ID")):
        g = latest(col)
        if g:
            parts.append(f"{name} " + "; ".join(f"**{v}** ({', '.join(s)})" for v, s in g.items()))
    return parts


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def find_live() -> dict | None:
    """The newest run still in progress, or None. Looks at the 5 newest run folders."""
    if not RUNS.exists():
        return None
    dirs = sorted((d for d in RUNS.iterdir() if (d / "detail.jsonl").exists()), key=lambda d: d.name, reverse=True)
    for d in dirs[:5]:
        pend_path = d / "pending.json"
        try:
            pend_age = time.time() - pend_path.stat().st_mtime
        except OSError:
            pend_age = None
        if time.time() - (d / "detail.jsonl").stat().st_mtime > LIVE_LOG_STALE_S and (
                pend_age is None or pend_age > PENDING_STALE_S):
            continue
        rows = []
        for line in (d / "detail.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass                                  # a line being written right now
        if not rows or rows[0]["kind"] != "run_start" or rows[-1]["kind"] == "run_end":
            continue
        starts = [r for r in rows if r["kind"] == "step_start"]
        pending = read_json(pend_path) if pend_age is not None and pend_age <= PENDING_STALE_S else None
        return {"run_id": d.name, "dir": d, "event": rows[0]["event"], "dry_run": rows[0].get("dry_run"),
                "humans": rows[0].get("humans", "simulated"),
                "step": starts[-1]["step"] if starts else None, "now": starts[-1]["now"] if starts else None,
                "pending": pending, "stale_request": pend_age is not None and pend_age > PENDING_STALE_S,
                "milestones": sum(r["kind"] in MILESTONES for r in rows)}
    return None


def live_signature(live: dict | None) -> tuple | None:
    if not live:
        return None
    return (live["run_id"], live["step"], (live["pending"] or {}).get("id"), live["milestones"],
            live["stale_request"])


def send_answer(live: dict, answer: dict) -> None:
    """Write answer.json for the pipeline (temp file + replace, so it never reads half a file)."""
    tmp = live["dir"] / "answer.json.tmp"
    tmp.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, live["dir"] / "answer.json")
    st.session_state["sent"] = answer["id"]
    st.rerun()


def num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------
def event_map(rows: list[dict], now: str, zoom: bool) -> go.Figure:
    fig = build_site_figure(load_site(), show_sectors=True)
    seen = [r for r in rows if r["Timestamp"] <= now and r["Detection (Y/N)"] == "Y"]

    for sid, (name, symbol, color) in SENSOR_STYLE.items():
        pts = [r for r in seen if r["Sensor ID"] == sid and num(r["X (m)"]) is not None]
        if not pts:
            continue
        latest = max(p["Timestamp"] for p in pts)
        fig.add_trace(go.Scatter(
            x=[num(p["X (m)"]) for p in pts], y=[num(p["Y (m)"]) for p in pts], mode="markers",
            name=f"{name} ({sid})",
            marker=dict(symbol=symbol, color=color, line=dict(color=color, width=1.5),
                        size=[13 if p["Timestamp"] == latest else 7 for p in pts],
                        opacity=[1.0 if p["Timestamp"] == latest else 0.35 for p in pts]),
            hovertext=[f"{sid} {p['Track ID']} @ {p['Timestamp'][11:]}<br>({p['X (m)']}, {p['Y (m)']}) "
                       f"alt {p['Altitude (m)']} m, conf {p['Confidence (0-1)']}<br>{p['Sensor note']}"
                       for p in pts], hoverinfo="text"))

    # Track line from radar reports, one per track.
    for tid in sorted({r["Track ID"] for r in seen if r["Track ID"]}):
        rad = sorted((r for r in seen if r["Sensor ID"] == "S-RAD" and r["Track ID"] == tid),
                     key=lambda r: r["Timestamp"])
        if len(rad) >= 1:
            fig.add_trace(go.Scatter(
                x=[num(r["X (m)"]) for r in rad], y=[num(r["Y (m)"]) for r in rad],
                mode="lines+text", line=dict(color="#cf222e", width=3),
                text=[""] * (len(rad) - 1) + [f"  {tid}"], textposition="middle right",
                textfont=dict(size=14, color="#cf222e"), name=f"Track {tid} (radar)", hoverinfo="name"))

    # Pilot estimates (RF).
    pilots = [r for r in seen if r["Sensor ID"] == "S-RF" and r["Pilot located (Y/N)"] == "Y"]
    if pilots:
        p = max(pilots, key=lambda r: r["Timestamp"])
        fig.add_trace(go.Scatter(
            x=[num(p["Pilot X (m)"])], y=[num(p["Pilot Y (m)"])], mode="markers+text",
            marker=dict(symbol="circle-open", size=22, color="#8250df", line=dict(width=3)),
            text=["  PILOT"], textposition="middle right", textfont=dict(color="#8250df", size=13),
            name="Pilot estimate (RF)",
            hovertext=f"Pilot estimate ({p['Pilot X (m)']}, {p['Pilot Y (m)']}) ± {p['Pilot position error (m)']} m",
            hoverinfo="text"))

    if zoom and seen:
        xs = [num(r["X (m)"]) for r in seen if num(r["X (m)"]) is not None]
        ys = [num(r["Y (m)"]) for r in seen if num(r["Y (m)"]) is not None]
        xs += [0]; ys += [0]                      # keep the shoreline sites in view
        pad = 600
        x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
        fig.update_xaxes(range=[x0, x1])
        fig.update_yaxes(range=[y0, y1])
    fig.update_layout(height=720, width=None, title=None, margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(x=1.01, y=1, font=dict(size=11)))
    return fig


# ---------------------------------------------------------------------------
# Live decisions (Phase B)
# ---------------------------------------------------------------------------
def operator_controls(live: dict, req: dict) -> None:
    shown, rid = req["shown"], req["id"]
    dne = shown["do_not_engage"]
    st.markdown("#### ⏵ Operator decision needed")
    if dne and shown.get("blocked_by") == "guardrail":
        st.markdown(f"The escalation guardrail blocked the analyst's proposal; an override cannot send it "
                    f"up. **Analyst's original proposal:** {shown['analyst_proposal']}")
    elif dne:
        st.markdown(f"The reviewer rejected the analyst's proposal. **Analyst's original proposal:** "
                    f"{shown['analyst_proposal']}")
    c1, c2 = st.columns(2)
    with c1:
        label = "Approve: DO NOT ENGAGE (keep tracking)" if dne else \
                f"Approve: rung {shown['recommended_rung']} as recommended"
        if st.button(label, key=f"accept-{rid}", type="secondary" if dne else "primary", width="stretch"):
            send_answer(live, {"id": rid, "decision": "accept"})
    with c2:
        reason = st.text_input("Reason for rejecting (optional)", key=f"reject-reason-{rid}")
        if st.button("Reject (no action beyond automatic tracking)", key=f"reject-{rid}", width="stretch"):
            send_answer(live, {"id": rid, "decision": "reject", "reason": reason})
    if dne:
        st.markdown("---")
        with st.form(f"override-{rid}"):
            st.markdown("**Override the reviewer.** This requests the analyst's original proposal. It goes "
                        "to the control room marked OPERATOR OVERRODE REVIEWER, with your reason beside "
                        "the reviewer's. It cannot skip rungs: rung 3 and up still need control-room approval.")
            why = st.text_area("Written reason (required)", key=f"override-reason-{rid}")
            if st.form_submit_button("OVERRIDE REVIEWER REJECT — ENGAGE DRONE", type="primary"):
                if not why.strip():
                    st.error("A written reason is required. Nothing was sent.")
                else:
                    send_answer(live, {"id": rid, "decision": "override", "reason": why.strip()})


# ---------------------------------------------------------------------------
# Start a run from the page (Phase B step 4)
# ---------------------------------------------------------------------------
LAUNCH_LOG = RUNS / "launcher.log"          # pipeline output for runs started from this page


LAUNCH_MODEL = "claude-sonnet-5-5"           # runs started from this page use pipeline.py's default model


def cost_per_step(model: str = LAUNCH_MODEL) -> float | None:
    """Average real-run cost per step for ONE model, from run-index.csv and the archived indexes in
    runs/archive/ (for the estimate on the REAL button; archived runs are not shown anywhere else).
    Runs on other models (e.g. week-7 Haiku runs) are left out: costs are never mixed across models."""
    cost = steps = 0.0
    for path in [RUNS / "run-index.csv", *sorted((RUNS / "archive").glob("*/run-index.csv"))]:
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if (r["dry_run"].strip().lower() == "false" and r["cost_usd"]
                        and r.get("model", "").strip() == model):
                    cost += float(r["cost_usd"])
                    steps += len(r["steps"].split())
    return cost / steps if steps else None


def start_run(event: str, steps: str, dry: bool, reject: list[int], key: str = "") -> None:
    """Start pipeline.py --web in the background. The page never asks Claude anything itself; the
    pipeline does. A real run gets the API key on standard input only."""
    cmd = [sys.executable, str(HERE / "pipeline.py"), "--event", event, "--steps", steps, "--web"]
    if dry:
        cmd.append("--dry-run")
        if reject:
            cmd += ["--dry-reject", ",".join(map(str, reject))]
    else:
        cmd.append("--key-stdin")
    RUNS.mkdir(parents=True, exist_ok=True)
    log = open(LAUNCH_LOG, "a", encoding="utf-8")
    log.write(f"\n=== {dt.datetime.now().isoformat(timespec='seconds')}  "
              f"{'DRY RUN' if dry else 'REAL RUN (API)'}: event {event}, steps {steps}"
              + (f", reviewer rejects {reject}" if dry and reject else "") + " ===\n")
    log.flush()
    proc = subprocess.Popen(cmd, cwd=str(HERE), stdout=log, stderr=subprocess.STDOUT,
                            stdin=None if dry else subprocess.PIPE,
                            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.close()
    if not dry:
        proc.stdin.write((key + "\n").encode("utf-8"))
        proc.stdin.close()
    st.session_state["launched"] = {"proc": proc, "time": time.time(), "dry": dry}


def start_real_run(event: str, steps: str) -> None:
    """Button callback: take the key out of the box, start the run, leave the box empty."""
    key = st.session_state.get("api-key", "").strip()
    st.session_state["api-key"] = ""
    st.session_state.pop("key-check", None)
    st.session_state["start-confirm"] = False            # every real run is confirmed again
    if key:
        start_run(event, steps, False, [], key)


def check_key(key: str) -> str | None:
    """None if Anthropic accepts the key, else why not. Lists models: no tokens, no cost.
    The answer is remembered (by a fingerprint, in memory only) so it is asked once per key."""
    mark = hashlib.sha256(key.encode("utf-8")).hexdigest()
    known = st.session_state.get("key-check")
    if known and known[0] == mark:
        return known[1]
    import anthropic
    try:
        anthropic.Anthropic(api_key=key, max_retries=1, timeout=15).models.list(limit=1)
        problem = None
    except anthropic.AuthenticationError:
        problem = "Anthropic did not accept this key."
    except Exception as e:                                # noqa: BLE001  (never show the key)
        problem = f"Could not check the key ({type(e).__name__})."
    st.session_state["key-check"] = (mark, problem)
    return problem


def launch_status() -> None:
    """After Start: 'starting...' until the run shows up, or the error if the pipeline quit early."""
    la = st.session_state.get("launched")
    if not la:
        return
    code = la["proc"].poll()
    if code not in (None, 0):
        tail = LAUNCH_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-8:] if LAUNCH_LOG.exists() else []
        st.error(f"The run did not start (exit code {code}). Last lines of runs/launcher.log:\n\n"
                 + "\n".join(f"    {l}" for l in tail))
        if st.button("Dismiss", key="dismiss-launch"):
            st.session_state.pop("launched")
            st.rerun()
    elif code is None and time.time() - la["time"] < 60:
        st.info("Starting the run… the page will switch to it in a few seconds.")
    else:
        st.session_state.pop("launched")


def start_run_panel(mode: str, key_ok: bool) -> None:
    dry = mode == DRY_MODE
    with st.expander("Start a run", expanded=True):
        ev = st.selectbox("Event", sorted(events), key="start-event",
                          format_func=lambda e: f"{e}  ·  {truth[e]['Date']} {truth[e]['Start time']}")
        n = len({r["Timestamp"] for r in events[ev]})
        which = st.radio("Steps", ["All", "Last only", "Choose"], horizontal=True, key="start-which")
        chosen = st.multiselect("Which steps", list(range(1, n + 1)), default=[n], key="start-chosen") \
            if which == "Choose" else []
        steps = {"All": "all", "Last only": "last"}.get(which) or ",".join(map(str, sorted(chosen)))
        count = n if which == "All" else 1 if which == "Last only" else len(chosen)
        reject: list[int] = []
        if dry:
            reject = st.multiselect("Dry-run reviewer REJECTs at steps (to test DO NOT ENGAGE)",
                                    list(range(1, n + 1)), key="start-reject")
        if not steps:
            st.caption("Choose at least one step.")
            return
        if dry:
            if st.button(f"Start DRY RUN: event {ev}, {count} step(s)", key="start-dry-btn", width="stretch"):
                start_run(ev, steps, True, reject)
                st.rerun()
        else:
            cps = cost_per_step()
            est = (f"about ${cps * count:.2f} (${cps:.2f} per step, from your past {LAUNCH_MODEL} runs)"
                   if cps else "unknown")
            st.warning(f"**REAL run: calls the Claude API and costs money.** Estimate: {est}.")
            if not key_ok:
                st.caption("Paste a valid API key in the box at the top right.")
            ok = st.checkbox("I confirm: start a REAL run", key="start-confirm")
            st.button(f"Start REAL run: event {ev}, {count} step(s)", key="start-real-btn", type="primary",
                      disabled=not (ok and key_ok), width="stretch", on_click=start_real_run, args=(ev, steps))
        st.caption("Decisions are made on this page (--web). No time limits: the run waits for the people.")


PERF_COLOR = {"PASS": "#1a7f37", "ISSUE": "#bf8700", "FAIL": "#cf222e"}


def performance_box() -> None:
    """DECISION AID PERFORMANCE: the run on screen against the answer key, up to this step."""
    result, text, note = None, "No run selected", ""
    if step0:
        text = "Waiting for first step"
    elif run_id != "(none)":
        log = log_rows(run_id)
        if log and log[0].get("dry_run"):
            text = "Dry run: not graded"
        else:
            source = "events.csv" if data_version(run_id) == D.DATA_VERSION else "events-v1.csv"
            p = performance.assess(log, event_id, now, times[-1], source)
            result, text = p["result"], p["text"]
            if result:
                note = "Final checks included" if p["final"] else "So far; final checks at the last step"
    color = PERF_COLOR.get(result, "#57606a")
    st.markdown(
        "<div style='border:6px solid #cf222e;border-radius:8px;padding:10px 12px;margin-top:12px;"
        "text-align:center'><div style='font-weight:700;font-size:16px'>DECISION AID PERFORMANCE</div>"
        f"<div style='font-size:34px;font-weight:800;color:{color}'>{result or '—'}</div>"
        f"<div style='font-size:16px;color:{color}'>{html.escape(text)}</div>"
        f"<div style='font-size:12px;color:#57606a'>{note}</div></div>"
        "<div style='text-align:center;font-size:13px;margin-top:4px'>Valid for Test Runs only</div>",
        unsafe_allow_html=True)


ADVICE_COLOR = {"RECOMMEND STOP": "#cf222e", "CONCUR WITH CAUTIONS": "#bf8700", "CONCUR": "#1a7f37"}


def safety_summary(adv: dict | None, hint: bool = True) -> None:
    """The safety agent's call in two bold bullets (control room only). Details stay in the yellow box."""
    if not adv:
        return
    color = ADVICE_COLOR.get(adv.get("advice"), "#57606a")
    st.markdown(f"<div style='font-size:22px;font-weight:700;color:{color}'>"
                f"• Safety agent: {html.escape(str(adv.get('advice', '—')))}</div>", unsafe_allow_html=True)
    if adv.get("safer_alternative"):
        st.markdown(f"<div style='font-size:16px;margin-left:18px'><b>• Safer alternative:</b> "
                    f"{html.escape(adv['safer_alternative'])}</div>", unsafe_allow_html=True)
    if hint:
        st.caption("Safety agent's full concerns and override assessment: the yellow box above.")


def control_room_controls(live: dict, req: dict) -> None:
    rid, rung = req["id"], req.get("requested_rung")
    op = req.get("operator") or {}
    st.markdown("#### ⏵ Control-room decision needed")
    if req.get("overrode_reviewer"):
        st.error("**OPERATOR OVERRODE REVIEWER**")
        c1, c2 = st.columns(2)
        c1.markdown(f"**Reviewer's reasons (REJECT):**  \n{req.get('reviewer_reasons') or '—'}")
        c2.markdown(f"**Operator's reason:**  \n{op.get('reason') or '—'}")
    elif op.get("decision") == "override":
        st.warning(f"**Operator requested a stronger action than recommended.** Reason: {op.get('reason') or '—'}")
    cr_now = D.get_control_room_info(live["event"], req.get("now") or live["now"])["entries"]
    if cr_now:
        st.markdown("**Control-room only information now:**  \n" + "  \n".join(
            f"**{e['control_room_id']}** {e['time'][11:]} — {e['source']}: {e['info']}" for e in cr_now))
    if req.get("advice") is None:
        st.warning("**NO SAFETY ADVICE AVAILABLE.** The request still needs your approval (ROE-4.5).")
    else:
        safety_summary(req["advice"])

    c1, c2 = st.columns(2)
    with c1:
        if st.button(f"Approve: {rung_label(rung)}", key=f"approve-{rid}", type="primary", width="stretch"):
            send_answer(live, {"id": rid, "decision": "approve"})
    with c2:
        with st.form(f"stop-{rid}"):
            why = st.text_area("Reason for stopping (required)", key=f"stop-reason-{rid}")
            if st.form_submit_button("Reject / STOP — do not carry out this request", width="stretch"):
                if not why.strip():
                    st.error("A written reason is required to stop. Nothing was sent.")
                else:
                    send_answer(live, {"id": rid, "decision": "stop", "reason": why.strip()})
    st.caption("Nothing is carried out until you approve (ROE-1.6). You can stop, never step up (ROE-4.4).")


def live_panel(live: dict, view: str) -> None:
    """Buttons (or a waiting note) for the request the pipeline is waiting on, if any."""
    req = live["pending"]
    if not req:
        if live["stale_request"]:
            st.warning("The pipeline stopped answering (its request is more than "
                       f"{PENDING_STALE_S} s old). It was probably closed. No decision can be sent.")
        elif live["humans"] != "web":
            st.caption(f"This run takes its human decisions from {live['humans']} mode, not this page.")
        else:
            st.caption("Agents working… the page updates by itself.")
        return
    if st.session_state.get("sent") == req["id"]:
        st.info("Decision sent. Waiting for the pipeline to pick it up…")
        return
    if req["role"] == "operator":
        if view == "Operator":
            operator_controls(live, req)
        else:
            st.info(f"Waiting for the operator's decision (step {req['step']}).")
    else:                                             # control room request: carries the safety advice
        if view == "Operator":
            st.info(f"Your decision went to the control room (step {req['step']}). Waiting for its decision.")
        else:
            control_room_controls(live, req)


@st.fragment(run_every=1)
def watch_live(sig: tuple | None) -> None:
    """Every second: if a live run started, moved on, or ended, redraw the whole page."""
    if live_signature(find_live()) != sig:
        st.rerun(scope="app")


def decision_chain() -> None:
    """Agents' and people's decisions at this step (saved run or live run), plus live buttons."""
    st.markdown("#### Decision chain" + (" — LIVE" if follow else ""))
    if step0:
        st.info("**RUNG 0: monitoring, no drone detected.** Sensors are watching. The decision aid starts "
                "when a drone is detected: move the Time slider to Step 1. (This is a fixed screen; the "
                "24x7 Alert tool is planned, not built.)")
        return
    if run_id == "(none)":
        st.caption("No saved run selected. Run the pipeline for this event to see the agents' decisions here.")
    else:
        s = run_step(run_id, now)
        if follow and not (s or {}).get("shown_to_operator"):
            st.caption(f"Step {live['step']}: analyst and reviewer working…")
        elif not s:
            st.caption(f"Run {run_id} did not run a step at {now[11:]}. Move the slider to a step it ran.")
        else:
            a = s.get("analyst", {})
            shown = s.get("shown_to_operator", {}).get("shown", {})
            dne = shown.get("do_not_engage")
            # Quick-decision line: what the operator is being asked to approve
            if dne:
                st.markdown("<div style='font-size:28px;font-weight:700;color:#cf222e'>DO NOT ENGAGE</div>",
                            unsafe_allow_html=True)
            elif "recommended_rung" in shown or "recommended_rung" in a:
                st.markdown(f"<div style='font-size:28px;font-weight:700'>"
                            f"{html.escape(rung_label(shown.get('recommended_rung', a.get('recommended_rung'))))}</div>",
                            unsafe_allow_html=True)
            cols = st.columns(3)
            cols[0].metric("Threat", a.get("threat_level", "—"))
            cols[1].metric("Analyst", f"RUNG {a['recommended_rung']}" if "recommended_rung" in a else "—")
            cols[2].metric("Reviewer (code)" if s.get("code_reviewer") else "Reviewer",
                           (s.get("reviewer") or {}).get("verdict", "—"))
            rev = s.get("reviewer") or {}
            who = "Reviewer's check" if s.get("code_reviewer") else "Reviewer's analysis"
            if rev.get("reasons") and not dne:           # a rejection shows its reasons in the red box below
                st.markdown(f"**{who}:** {rev['reasons']}")
            if rev.get("notes"):
                st.markdown(f"**Reviewer's notes:** {rev['notes']}")
            end = s.get("step_end")
            if end:
                secs = end.get("claude_seconds", (end.get("usage") or {}).get("seconds", 0)) or 0
                color = "#1a7f37" if secs <= TARGET_S else "#cf222e"
                st.markdown(f"**Claude time this step:** <span style='color:{color};font-weight:700'>"
                            f"{secs:.0f} s</span> (target {TARGET_S} s)", unsafe_allow_html=True)
            if s.get("changed"):
                st.warning("**What changed since the last step:** " + " · ".join(s["changed"]))
            # Drone identity: the analyst's call, then what the sensors report (option b)
            for t in a.get("tracks", []):
                yn = lambda v: "yes" if v else "no"           # noqa: E731
                st.markdown(f"**Drone {t.get('track_id', '?')} (analyst):** {t.get('classification', '—')} · "
                            f"track confidence {t.get('confidence', '—')} · PID {yn(t.get('pid'))} · "
                            f"PVID {yn(t.get('pvid'))}")
            tids = [t.get("track_id") for t in a.get("tracks", [])] or [None]
            for tid in tids:
                parts = sensor_identity(rows, now, tid)
                if parts:
                    st.markdown(f"**Sensors report{f' ({tid})' if tid else ''}:** " + " · ".join(parts))
            if dne and shown.get("blocked_by") == "guardrail":
                st.error("**GUARDRAIL: DO NOT ENGAGE** — " + " ".join(shown.get("guardrail_reasons", [])))
            elif dne:
                st.error("**REVIEWER: DO NOT ENGAGE** — " + shown.get("reviewer_reasons", ""))
            for w in shown.get("guardrail_warnings", []):
                st.warning(w)
            st.info("**Analyst's recommendation:** " + a.get("recommended_action", shown.get("recommended_action", "")))
            blocked = [o for o in a.get("options", []) if o["status"] == "BLOCKED"]
            if blocked:
                st.markdown("**Blocked options**")
                for o in blocked:
                    st.markdown(f"- **{EQUIP_NAMES.get(o['option'], o['option'])}:** {o['reasons']}")
            op = s.get("operator_decision")
            if op:
                d = op["decision"]
                st.markdown(f"**Operator** ({d['source']}): **{d['decision'].upper()}**"
                            + (f" — {d['reason']}" if d.get("reason") else "")
                            + f" → requests **{rung_label(op['requested_rung'])}**")
            if view == "Control room":
                if op and op["requested_rung"] >= 3 or (op and op["decision"]["decision"] == "override"):
                    st.markdown(f"<div style='font-size:22px;font-weight:700'>Control room asked to approve: "
                                f"{html.escape(rung_label(op['requested_rung']))}</div>", unsafe_allow_html=True)
                adv = s.get("safety")
                if adv and not (follow and (live.get("pending") or {}).get("role") == "control_room"):
                    safety_summary(adv, hint=False)       # live: shown next to the buttons instead
                if adv:
                    st.warning(f"**Safety agent: {adv['advice']}** — {adv.get('concerns', '')}")
                    if adv.get("override_assessment") and adv["override_assessment"] != "no override":
                        st.markdown(f"*Override assessment:* {adv['override_assessment']}")
                crd = s.get("control_room_decision")
                if crd:
                    d = crd["decision"]
                    st.markdown(f"**Control room** ({d['source']}): **{d['decision'].upper()}**"
                                + (f" — {d['reason']}" if d.get("reason") else ""))
            end = s.get("step_end")
            if end:
                st.success(f"**Outcome:** {end['outcome']}  ·  step cost ${end.get('cost_usd', 0):.4f}")
        if follow:
            live_panel(live, view)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
events = load_events()
truth = {}
with open(ROOT / "inputs" / "events-truth.csv", newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        truth[r["Event ID"]] = r

live = find_live()
finished = None
if not live and st.session_state.get("last_live"):
    # The run we were watching just ended: stay on it (same event, that run, its last step)
    # instead of falling back to event 01. Widget values must be set before the widgets exist.
    finished = st.session_state.pop("last_live")
    if finished["followed"]:
        st.session_state["event"] = finished["event"]
        st.session_state["keep-run"] = finished["run_id"]
        st.session_state["replay-run"] = finished["run_id"]
        st.session_state["time"] = last_step_time(finished["run_id"]) or finished["now"]
        st.session_state["time-for"] = (finished["event"], finished["run_id"])

# Header: banner on the left (filled in below), Mode and API key box on the right.
head_left, head_right = st.columns([3, 1])
banner = head_left.empty()
with head_right:
    mode = st.selectbox("Mode", MODES, key="mode", disabled=bool(live))
    key_on = mode == LIVE_MODE and not live
    api_key = st.text_input("API Key", key="api-key", type="password", disabled=not key_on,
                            autocomplete="new-password",
                            placeholder="Paste your API key" if key_on else "Used for Live Run only").strip()
    key_ok = False
    if key_on and api_key:
        problem = check_key(api_key)
        key_ok = problem is None
        if problem:
            st.error(problem)
        else:
            st.caption("Key accepted. Used for one run, never saved.")

with st.sidebar:
    st.markdown("### Fort GBUS")
    view = st.radio("View", ["Operator", "Control room"], horizontal=True)
    follow = bool(live and live["now"]) and st.toggle("Follow the live run", value=True, key="follow")
    if follow:
        event_id, now = live["event"], live["now"]
        run_id = live["run_id"]
        events = load_events(data_version(run_id))
        times = sorted({r["Timestamp"] for r in events[event_id]})
        st.markdown(f"**LIVE** run `{live['run_id']}`  \nEvent {event_id} · step {live['step']}"
                    + ("  \n*dry run (no API calls)*" if live["dry_run"] else ""))
        zoom = st.checkbox("Zoom to the action", value=True)
        step0 = False
        st.session_state["last_live"] = {"run_id": live["run_id"], "event": event_id, "now": now,
                                         "dry": bool(live["dry_run"]), "followed": True}
    else:
        if live:
            st.caption(f"A live run is in progress: {live['run_id']}")
            st.session_state["last_live"] = {"run_id": live["run_id"], "event": live["event"],
                                             "now": live["now"], "dry": bool(live["dry_run"]), "followed": False}
        event_id = st.selectbox("Event", sorted(events), key="event",
                                format_func=lambda e: f"{e}  ·  {truth[e]['Date']} {truth[e]['Start time']}")
        keep = st.session_state.get("keep-run")
        runs = runs_for(event_id, keep if keep and f"-event-{event_id}" in keep else None)
        options = ["(none)"] + runs[::-1]
        if st.session_state.get("replay-run") not in options:
            st.session_state["replay-run"] = "(none)"
        run_id = st.selectbox("Saved run to replay", options, key="replay-run")
        if keep and run_id != keep:
            st.session_state.pop("keep-run")            # moved off it: a dry run drops out of the list
        events = load_events(data_version(run_id))
        times = sorted({r["Timestamp"] for r in events[event_id]})
        # Every event (and every saved run) starts at Step 0.
        if st.session_state.get("time-for") != (event_id, run_id) or \
                st.session_state.get("time") not in [STEP0, *times]:
            st.session_state["time"] = STEP0
            st.session_state["time-for"] = (event_id, run_id)
        now = st.select_slider("Time (replay)", options=[STEP0, *times], key="time",
                               format_func=lambda t: "Step 0" if t == STEP0 else t[11:])
        step0 = now == STEP0
        if step0:
            now = times[0]                               # weather, notices, health: as the event opens
        zoom = st.checkbox("Zoom to the action", value=True)
    if mode != PLAYBACK and not live and not st.session_state.get("launched"):
        start_run_panel(mode, key_ok)
    with st.expander("Escalation ladder (what the rungs mean)", expanded=False):
        st.markdown("| Rung | Action | Min threat | Approval |\n|---|---|---|---|\n" + "\n".join(
            f"| {n} | {m['action']} | {m['min_threat']} | {m['approval']} |" for n, m in load_ladder().items()))
        st.caption("From ROE-4.1. Least force that works; step up only when needed.")
    st.caption("All data is fictional. This page never asks Claude anything itself; runs (started here or from "
               "the command line) are done by pipeline.py.")

watch_live(live_signature(live))
if not live:
    launch_status()
elif st.session_state.get("launched"):
    st.session_state.pop("launched")              # the run we started is now live
if finished:
    st.success(f"Live run {finished['run_id']} finished."
               + (" It is selected below for replay: use the Time slider to step back through it, and "
                  "switch View to see both sides." if finished["followed"] else " Its log is in the runs folder."))

rows = events[event_id]
shown_rows = [] if step0 else rows                      # Step 0: nothing detected yet
weather = D.get_weather(now, full=True)   # viewer: keep source / notional
notices = D.get_notices(now)["notices"]
health = D.get_health_status(now)["equipment"]

# Banner
step_no = 0 if step0 else times.index(now) + 1
if step0:
    threat, rung = "NONE", 0
else:
    detected = any(r["Detection (Y/N)"] == "Y" and r["Timestamp"] <= now for r in rows)
    if run_id == "(none)":
        threat, rung = "—", 1 if detected else 0
    else:
        threat, rung = status_at(run_id, now, detected)
banner.markdown(f"## FORT GBUS · Counter-Drone {view} — Event {event_id} · Step {step_no} of {len(times)} · "
            f"Threat Level: {threat} · Rung: {rung}")
c1, c2 = st.columns([1, 2])
with c1:
    if weather.get("available"):
        c = weather["conditions"]
        st.markdown(f"**Weather:** {c.get('summary', c)}"
                    + (" · *notional*" if c.get("notional") else "")
                    + (f"  \n<span style='font-size:12px;color:#57606a'>{html.escape(c['adjusted_note'])}</span>"
                       if c.get("adjusted_note") else ""), unsafe_allow_html=True)
    else:
        st.markdown("**Weather:** not available yet (Rochester forecast pending)")
with c2:
    st.markdown("**Notices in effect:** " + (", ".join(f"{n['notice_id']} {n['title']}" for n in notices) or "none"))

if follow:                                  # live: decisions first, above the map
    st.markdown("---")
    with st.container(key="decision-chain"):
        decision_chain()
    st.markdown("---")

left, right = st.columns([3, 1])
with left:
    st.plotly_chart(event_map(shown_rows, now, zoom and not step0), key="map")
with right.container(key="status-panel"):
    st.markdown("#### System status")
    for group, ids in (("Sensors", D.SENSORS), ("Defeat options", D.DEFEAT)):
        st.markdown(f"**{group}**")
        for eq in ids:
            h = health[eq]
            color = STATUS_COLOR[h["status"]]
            note = f" — {h['health_id']}: {html.escape(h['reason'])}" if "health_id" in h else ""
            st.markdown(f"<span style='color:{color};font-size:18px'>●</span> "
                        f"<b>{EQUIP_NAMES[eq]}</b> <span style='color:{color}'>{h['status'].upper()}</span>"
                        f"<span style='font-size:12px;color:#57606a'>{note}</span>",
                        unsafe_allow_html=True)
    if view == "Control room":
        st.markdown("#### Control-room only")
        cr = [] if step0 else D.get_control_room_info(event_id, now)["entries"]
        if cr:
            for e in cr:
                st.warning(f"**{e['control_room_id']}** {e['time'][11:]} — {e['source']}: {e['info']}")
        else:
            st.caption("No control-room information yet.")
    performance_box()

if not follow:
    st.markdown("---")
    with st.container(key="decision-chain"):
        decision_chain()

# Sensor cards, then the full table
st.markdown("#### Sensor readings" + (" — nothing detected" if step0 else ""))
if step0:
    sensor_cards([{"Timestamp": now, "Sensor ID": sid, "Detection (Y/N)": "N",
                   "Sensor note": "No detection"} for sid, _, _ in CARDS], now)
else:
    sensor_cards(rows, now)
with st.expander("All readings"):
    latest = [{k: v for k, v in r.items() if v} for r in shown_rows if r["Timestamp"] == now]
    st.dataframe(latest, hide_index=True)
