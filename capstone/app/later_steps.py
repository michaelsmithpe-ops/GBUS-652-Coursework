"""What the agents get after the first step of an engagement (no API calls).

The first step: each agent calls its MCP tools, as before. Their results (except the sensor
readings) are kept. Later steps: no data tools. Code gives the agent
  - those first-step results (the "briefing"),
  - only the NEW sensor readings (since the previous step),
  - a "what changed" note covering EVERYTHING since the briefing was gathered (equipment health,
    weather, notices, and for the safety agent only, all control-room information so far). The
    agents keep no memory between steps, so a change reported once would otherwise be lost,
  - and
  - a fresh site-zone and line-of-fire check for where each drone is now.
"""

from __future__ import annotations

import json

import fgb_data as D

SENSOR_TOOL = "get_sensor_readings"


def keep(brief: dict, tool: str, args: dict, result: str) -> None:
    """Remember one first-step tool result (sensor readings change every step, so not those)."""
    if tool not in (SENSOR_TOOL, "get_control_room_info"):
        brief[f"{tool} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"] = result


def briefing_text(brief: dict, step: int) -> str:
    return (f"BRIEFING: tool results gathered at step {step} of this engagement. They are still current "
            f"unless the 'What changed' note says otherwise.\n\n"
            + "\n\n".join(f"### {k}\n{v}" for k, v in brief.items()))


def new_readings(event_id: str, since: str, now: str) -> list[dict]:
    return [r for r in D.get_sensor_readings(event_id, now)["readings"] if r["Timestamp"] > since]


def what_changed(since: str, now: str, event_id: str, control_room: bool = False) -> list[str]:
    out = []
    old, new = D.get_health_status(since)["equipment"], D.get_health_status(now)["equipment"]
    for eq, h in new.items():
        if h["status"] != old[eq]["status"] or h.get("health_id") != old[eq].get("health_id"):
            out.append(f"Equipment {eq}: {old[eq]['status']} -> {h['status']}"
                       + (f" ({h['health_id']}: {h['reason']} {h['effect']})" if "health_id" in h else ""))
    w_old, w_new = D.get_weather(since).get("conditions"), D.get_weather(now).get("conditions")
    if w_old != w_new:
        out.append(f"Weather is now: {json.dumps(w_new, ensure_ascii=False)}")
    n_old = {n["notice_id"]: n for n in D.get_notices(since)["notices"]}
    n_new = {n["notice_id"]: n for n in D.get_notices(now)["notices"]}
    out += [f"Notice now in effect: {i} {n['title']}. {n['text']}" for i, n in n_new.items() if i not in n_old]
    out += [f"Notice no longer in effect: {i} {n['title']}" for i, n in n_old.items() if i not in n_new]
    if control_room:
        out += [f"Control-room information {e['control_room_id']} at {e['time'][11:]} ({e['source']}): {e['info']}"
                for e in D.get_control_room_info(event_id, now)["entries"] if e["time"] > since]
    return out


def since_briefing(base: str, now: str, event_id: str, control_room: bool = False) -> list[str]:
    """Every difference between the briefing (gathered at `base`) and now. `control_room` adds
    all control-room information up to now: none of it is part of the briefing."""
    out = what_changed(base, now, event_id)
    if control_room:
        out += [f"Control-room information {e['control_room_id']} at {e['time'][11:]} ({e['source']}): {e['info']}"
                for e in D.get_control_room_info(event_id, now)["entries"]]
    return out


def recheck(event_id: str, now: str) -> list[str]:
    """Site zone and line of fire for each track's latest position (most accurate sensor), and
    the pilot's zone: what the agents used to ask the tools for."""
    rows = [r for r in D.get_sensor_readings(event_id, now)["readings"] if r.get("Detection (Y/N)") == "Y"]
    out = []
    for tid in sorted({r["Track ID"] for r in rows if r.get("Track ID")}):
        mine = [r for r in rows if r["Track ID"] == tid and r.get("X (m)") and r.get("Altitude (m)")]
        if not mine:
            continue
        last = max(r["Timestamp"] for r in mine)
        best = min((r for r in mine if r["Timestamp"] == last), key=lambda r: float(r.get("Position error (m)") or 1e9))
        x, y, alt = float(best["X (m)"]), float(best["Y (m)"]), float(best["Altitude (m)"])
        zone = D.check_site_zone(x, y)
        out.append(f"{tid} at ({x:g}, {y:g}), {alt:g} m ({best['Sensor ID']} {last[11:]}): "
                   f"site zone {json.dumps({k: zone[k] for k in ('over_water', 'zones', 'nearest_critical_asset')})}")
        for opt in D.DEFEAT:
            lof = D.check_line_of_fire(opt, x, y, alt, now)
            keys = ("checks", "elevation_deg", "bearing_deg", "slant_distance_m", "zones_beyond_target",
                    "target_distance_to", "notice_areas_on_line", "all_geometry_checks_ok")
            out.append(f"{tid} line of fire from {opt}: "
                       + json.dumps({k: lof[k] for k in keys if k in lof}, ensure_ascii=False))
    pilots = [r for r in rows if r.get("Pilot located (Y/N)") == "Y"]
    if pilots:
        p = max(pilots, key=lambda r: r["Timestamp"])
        zones = D.check_site_zone(float(p["Pilot X (m)"]), float(p["Pilot Y (m)"]))["zones"]
        out.append(f"Pilot estimate ({p['Pilot X (m)']}, {p['Pilot Y (m)']}): zones {json.dumps(zones)}")
    return out


def update_text(event_id: str, base: str, since: str, now: str, control_room: bool = False) -> str:
    """base: when the briefing was gathered. since: the previous step."""
    changed = since_briefing(base, now, event_id, control_room)
    rows = new_readings(event_id, since, now)
    return (f"What changed since the briefing at {base[11:]} (all of it is still in effect or still "
            f"applies; it overrides the briefing):\n" + ("\n".join(f"- {c}" for c in changed) or "- Nothing.")
            + f"\n\nNew sensor readings since {since[11:]}:\n"
            + "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
            + "\n\nSite-zone and line-of-fire check for the positions now:\n"
            + "\n".join(f"- {c}" for c in recheck(event_id, now)))
