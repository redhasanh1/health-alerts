"""Who is seen first, and by which nurse. Plain code, no AI.

rules.py decides WHO gets an alert. This file only decides the ORDER and the NURSE:
  Level 1  emergency words
  Level 2  two alerts in one check-in, or alerts on more than one check-in
  Level 3  one alert; moves up to level 2 after waiting `raise_after_min`
Inside a level: overdue first, then getting worse or gone quiet before getting better, then the
longest wait, then the furthest past the alert level. Direction comes from the check-ins and the
pretend monitor. Nobody moves up into level 1.

Each nurse has one patient at a time. The levels and minutes are our own choices (config.json),
not medical rules.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import monitor, rules

STATE = Path(__file__).resolve().parent.parent / "data" / "nurses.json"
LOCK = threading.RLock()
LEAD = "lead"
WORSE = {"pain": 1, "mood": -1, "sleep": -1}
TREND_ORDER = {"went quiet": 0, "getting worse": 0, "about the same": 1, "getting better": 2, "back to usual": 3}


# ------------------------------------------------------------ saved state

def _blank(cfg):
    return {"nurses": {n: {"free": True, "helped": 0} for n in cfg["nurses"]}, "cases": {}}


def load(cfg) -> dict:
    s = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else _blank(cfg)
    for n in cfg["nurses"]:
        s["nurses"].setdefault(n, {"free": True, "helped": 0})
    # Free is never set by hand: a nurse is free unless they are with a patient.
    helping = {c["nurse"] for c in s["cases"].values() if c.get("status") == "with"}
    for n, v in s["nurses"].items():
        v["free"] = n not in helping
    return s


def save(s):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2), encoding="utf-8")


def clear():
    with LOCK:
        if STATE.exists():
            STATE.unlink()


# ------------------------------------------------------------ order

def trend(p: dict, kinds: set, cfg: dict) -> str:
    """Compares the newest answer with the one before it, only for what set off the alerts.
    The patient is only ever compared with their own usual level."""
    level = {"pain": cfg["pain_up"], "mood": cfg["mood_down"], "sleep": cfg["sleep_down"]}
    step, off, seen = 0.0, False, False
    for m in kinds & set(level):
        vals = [WORSE[m] * r.changes[m] for r in p["results"] if m in r.changes]
        if not vals:
            continue
        seen = True
        step += (vals[-1] - (vals[-2] if len(vals) > 1 else 0)) / level[m]
        off = off or vals[-1] > 0.05
    if not seen:
        return "about the same"
    if step > 1e-9:
        return "getting worse"
    if not off:
        return "back to usual"
    return "getting better" if step < -1e-9 else "about the same"


def describe(p: dict, dates: list[str], cfg: dict, since: float | None = None, now: float | None = None) -> dict:
    """Everything needed to place one patient: level, trend, wait, and the reasons in plain words."""
    now = time.time() if now is None else now
    hits = [r for r in p["alerts"] if r.checkin.date in dates]
    alerts = [a for r in hits for a in r.alerts]
    kinds = {a.kind for a in alerts}
    wait = max(0, int((now - since) // 60)) if since else 0
    emergency = "emergency" in kinds
    why = []
    if emergency:
        level = 1
        why.append("Emergency words in the check-in")
    elif len(hits) > 1:
        level = 2
        why.append(f"Alerts on {len(hits)} check-ins")
    elif len(alerts) > 1:
        level = 2
        why.append(f"{len(alerts)} alerts at the same time")
    elif not alerts:  # no official alert: a nurse chose this patient from "Please read these"
        level = 1 if any(x["urgent"] for x in p.get("read", []) if x["date"] in dates) else 3
        why.append("No official alert, but a nurse should read the message" if level == 1 else "No official alert: a question was skipped")
    else:
        level = 3
        why.append("One alert")
    if alerts and level == 3 and wait >= cfg["raise_after_min"]:
        level = 2
        why.append(f"Moved up after waiting {cfg['raise_after_min']} minutes")
    overdue = wait >= (cfg["overdue_emergency_min"] if emergency else cfg["overdue_min"])
    if overdue:
        why.append("Waiting too long")
    way = trend(p, kinds, cfg)
    if kinds - {"emergency"}:
        why.append(way.capitalize())
    device = monitor.way(p["id"])
    if device != monitor.STEADY:
        why.append(f"Pretend monitor: {device}")
        way = "getting worse" if device in (monitor.AWAY, monitor.FAR) or way == "getting worse" else "getting better"
    if p.get("quiet", 0) >= cfg["quiet_days"]:
        why.append(f"Went quiet: no check-in for {p['quiet']} days")
        way = "went quiet"
    lim = {"pain": cfg["pain_up"], "mood": cfg["mood_down"], "sleep": cfg["sleep_down"]}
    past = max((abs(r.changes[a.kind]) / lim[a.kind] for r in hits for a in r.alerts if a.kind in lim), default=0)
    return {"id": p["id"], "level": level, "emergency": emergency, "overdue": overdue, "trend": way, "wait": wait,
            "why": why, "sort": (level, not overdue, TREND_ORDER[way], -wait, -round(past, 3), p["id"])}


def plain_words(p: dict, date: str) -> list[str]:
    """What happened, short enough to read at a glance."""
    r = next(x for x in p["results"] if x.checkin.date == date)
    out = []
    for a in r.alerts:
        if a.kind == "emergency":
            line = f"\u201c{r.checkin.symptoms}\u201d"
            if line not in out:
                out.append(line)
        else:
            u = " hours" if a.kind == "sleep" else ""
            out.append(f"{a.kind.capitalize()} is {rules.fmt(a.value)}{u}, usually {rules.fmt(p['baseline'][a.kind])}")
    return out


# ------------------------------------------------------------ nurses

def _open(s, status=None):
    return {pid: c for pid, c in s["cases"].items()
            if c["status"] != "done" and (status is None or c["status"] == status)}


def nurse_case(s, nurse):
    """(patient id, case) this nurse is with or has been offered, or (None, None)."""
    for pid, c in _open(s).items():
        if c["nurse"] == nurse:
            return pid, c
    return None, None


def busy(s, nurse) -> bool:
    """A nurse is busy only while helping a patient. There is no switch: Done makes them free again."""
    return not s["nurses"][nurse]["free"]


def _pick(s, pid):
    """A free nurse with no patient: one who knows the patient first, then the one who helped fewest.
    Never a nurse who already gave this patient to someone else."""
    passed = (s["cases"].get(pid) or {}).get("passed", [])
    free = [n for n, v in s["nurses"].items() if v["free"] and nurse_case(s, n)[0] is None and n not in passed]
    knows = (s["cases"].get(pid) or {}).get("known_by")
    return min(free, key=lambda n: (n != knows, s["nurses"][n]["helped"]), default=None)


def in_line(s, out, now=None) -> list[dict]:
    """Patients nobody has yet, most urgent first."""
    ps = {p["id"]: p for p in out["patients"]}
    rows = [describe(ps[pid], c["dates"], out["cfg"], c["since"], now) for pid, c in _open(s, "waiting").items() if pid in ps]
    return sorted(rows, key=lambda d: d["sort"])


def _fill(s, out):
    """Offers the front of the line to each free nurse, on their screen."""
    for d in in_line(s, out):
        n = _pick(s, d["id"])
        if n is None:
            continue   # nobody can take this one (everyone free already passed it): try the next patient
        s["cases"][d["id"]].update(status="offered", nurse=n)


def assign_alert(out, pid: str, date: str) -> str:
    """Called for each alert just before its one email. Returns the nurse it goes to, or "lead"."""
    with LOCK:
        s = load(out["cfg"])
        c = s["cases"].get(pid)
        if c and c["status"] == "done" and date in c["dates"]:
            # A nurse already finished this patient for this check-in (email sent late): don't reopen them.
            return c.get("known_by") or LEAD
        if c and c["status"] != "done":
            if date not in c["dates"]:
                c["dates"].append(date)
        else:
            c = {"dates": [date], "since": time.time(), "status": "waiting", "nurse": None,
                 "known_by": (c or {}).get("known_by")}
            s["cases"][pid] = c
        if c["nurse"] is None:
            n = _pick(s, pid) or _bump_for_emergency(s, out, pid)
            if n:
                c.update(status="offered", nurse=n)
        save(s)
        return c["nurse"] or LEAD


def _is_emergency(out, pid, dates) -> bool:
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    return bool(p) and describe(p, dates, out["cfg"])["emergency"]


def _bump_for_emergency(s, out, pid):
    """No nurse is completely free. If this is an emergency, take a nurse who was only *asked* to see a
    patient without emergency words (never one who is with a patient). That patient goes back in line,
    and keeps their place by waiting time. Returns the nurse, or None."""
    c = s["cases"][pid]
    if not _is_emergency(out, pid, c["dates"]):
        return None
    passed = c.get("passed", [])
    asked = [(n, other_pid, other) for n in s["nurses"] if n not in passed
             for other_pid, other in [nurse_case(s, n)] if other and other["status"] == "offered"
             and not _is_emergency(out, other_pid, other["dates"])]
    if not asked:
        return None
    ps = {p["id"]: p for p in out["patients"]}
    # The nurse whose patient is least urgent gives way.
    n, _, other = max(asked, key=lambda x: describe(ps[x[1]], x[2]["dates"], out["cfg"])["sort"] if x[1] in ps else ())
    other.update(status="waiting", nurse=None)
    return n


def undo_alert(out, before: dict):
    """The email could not be sent, so put things back."""
    with LOCK:
        save(before)


def take(out, nurse: str, pid: str) -> bool:
    """The nurse pressed "I'm handling this"."""
    with LOCK:
        s = load(out["cfg"])
        c = s["cases"].get(pid)
        if nurse not in s["nurses"] or not c or c["status"] != "offered" or c["nurse"] != nurse:
            return False
        p = next((x for x in out["patients"] if x["id"] == pid), {})
        c.update(status="with", known_by=nurse, dates=sorted({*c["dates"], *p.get("small", [])}))
        s["nurses"][nurse]["free"] = False
        save(s)
        return True


def accept(out, nurse: str, pid: str) -> bool:
    """A nurse picks a patient (patient page), or the lead nurse assigns one ("Assign to" on the
    nurse board). Works before the email is sent, and for "Please read these" patients.
    Not if the nurse is busy or another nurse is already helping."""
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    with LOCK:
        s = load(out["cfg"])
        if not p or nurse not in s["nurses"] or not s["nurses"][nurse]["free"]:
            return False
        dates = [r.checkin.date for r in p["alerts"]] + [x["date"] for x in p.get("read", [])] + p.get("small", [])
        c = s["cases"].get(pid)
        if not dates or (c and c["status"] == "with"):
            return False
        _, other = nurse_case(s, nurse)
        if other and other is not c:   # this nurse was asked to see someone else: that patient goes back in line
            other.update(status="waiting", nurse=None)
        if not c or c["status"] == "done":
            c = s["cases"][pid] = {"dates": [], "since": time.time()}
        c.update(dates=sorted({*c["dates"], *dates}), status="with", nurse=nurse, known_by=nurse)
        s["nurses"][nurse]["free"] = False
        _fill(s, out)
        save(s)
        return True


def done(out, nurse: str):
    """The nurse pressed Done: the patient is finished and the nurse is free for the next one."""
    with LOCK:
        s = load(out["cfg"])
        if nurse not in s["nurses"]:
            return
        _, c = nurse_case(s, nurse)
        if c and c["status"] == "with":
            c.update(status="done", nurse=None)
            s["nurses"][nurse]["helped"] += 1
        s["nurses"][nurse]["free"] = True
        _fill(s, out)
        save(s)


def pass_on(out, nurse: str):
    """The nurse pressed "Give to someone else" on a patient they were asked to see. The patient goes
    to the next free nurse (never back to this one), or waits at the top of the line. This nurse stays
    free for the next patient."""
    with LOCK:
        s = load(out["cfg"])
        if nurse not in s["nurses"]:
            return
        _, c = nurse_case(s, nurse)
        if c and c["status"] == "offered":
            c.update(status="waiting", nurse=None, passed=sorted({*c.get("passed", []), nurse}))
        _fill(s, out)
        save(s)
