"""Health Alerts dashboard. Run: python run.py, then open http://localhost:5050"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, url_for

from . import mailer, monitor, rules, waiting
from .ai import DISCLAIMER, MODEL, broken_copies, check_summary, facts_for, have_ai, summarize_all, template_summary
from .mailer import SOURCE_LABEL, build, send
from .names import friendly, friendly_page

ROOT = Path(__file__).resolve().parent.parent
SENT = ROOT / "data" / "sent.json"
MAILPIT_UI = "http://localhost:8025"
NURSE_PORT, PATIENT_PORT = 5050, 5051
NURSE_URL, PATIENT_URL = f"http://localhost:{NURSE_PORT}", f"http://localhost:{PATIENT_PORT}"
PATIENT_PAGES = {"add", "arrive", "more", "send_all", "reset", "static"}   # all the patient side has
SENDING = threading.Lock()  # one batch of emails at a time, so no alert is sent twice

app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))


@app.after_request
def _friendly_names(r):
    """Every page says "Patient 5", not "P005". Not on "Try to fool the checker": it shows the AI's real text."""
    if r.mimetype == "text/html" and request.endpoint != "fool":
        r.set_data(friendly_page(r.get_data(as_text=True)))
    return r


def _sent():
    return json.loads(SENT.read_text()) if SENT.exists() else {}


def _key(pid, date):
    return f"{pid}|{date}"


LEAD_ID = "lead"


def _me():
    """Who is using this browser: a nurse ID, "lead", or None. Picked once on the "Who are you?" page
    and kept in a cookie. Not a sign-in (the brief lets us skip that): it stops nurses pressing each
    other's buttons by mistake, it doesn't stop someone who picks another name on purpose."""
    who = request.cookies.get("me", "")
    return who if who == LEAD_ID or who in rules.load_config()["nurses"] else None


def _not_you(nurse):
    """None if this browser may act as `nurse` (that nurse, or the lead nurse). Otherwise a redirect:
    to "Who are you?" if nobody is picked, or to the person's own screen."""
    me = _me()
    if me is None:   # e.g. a nurse clicked the link in an alert email: ask who they are, then go on to that page
        return redirect(url_for("who", next=request.path if request.method == "GET" else None))
    if me != LEAD_ID and me != nurse:
        return redirect(url_for("index"))
    return None


def _patient_site() -> bool:
    """The patient side runs on its own address (port 5051). Same tool, same data, only the patient pages."""
    return str(request.environ.get("SERVER_PORT")) == str(PATIENT_PORT)


OPEN_PAGES = {"who", "static", "guide", "monitor_json", None}   # the nurse site pages anyone can open before picking


@app.before_request
def _split_sites():
    if _patient_site():
        if request.endpoint == "index":
            return add()          # the patient side's home page is the check-in page
        if request.endpoint not in PATIENT_PAGES:
            return redirect("/")
    elif request.endpoint in ("add", "more"):
        return redirect(PATIENT_URL + "/")   # the nurse site links to the patient side, it doesn't host it
    elif (request.method == "GET" and _me() is None and request.endpoint not in OPEN_PAGES
          and not app.config.get("TESTING_OPEN")):
        # Nobody picked yet: "Who are you?" comes first, then the page they asked for.
        nxt = request.full_path.rstrip("?")
        return redirect(url_for("who", next=nxt) if nxt != "/" else url_for("who"))


@app.context_processor
def inject():
    return {"DISCLAIMER": DISCLAIMER, "fmt": rules.fmt, "LABELS": rules.LABELS, "METRICS": rules.METRICS,
            "MAILPIT_UI": MAILPIT_UI, "have_ai": have_ai(), "MODEL": MODEL, "SOURCE_LABEL": SOURCE_LABEL,
            "ME": _me(), "LEAD_ID": LEAD_ID, "PATIENT_SITE": _patient_site(), "PATIENT_URL": PATIENT_URL, "NURSE_URL": NURSE_URL}


@app.route("/who", methods=["GET", "POST"])
def who():
    """Three big buttons (one per nurse) and one for the lead nurse. Nothing else."""
    if request.method == "POST":
        me = request.form.get("who", "")
        if me != LEAD_ID and me not in rules.load_config()["nurses"]:
            return redirect(url_for("who"))
        nxt = request.form.get("next", "")
        go = url_for("nurses") if me == LEAD_ID else url_for("index")
        if nxt.startswith("/") and not nxt.startswith("//") and (me == LEAD_ID or not nxt.startswith("/nurse")
                                                                   or nxt == f"/nurse/{me}"):
            go = nxt   # the page they were going to, if it's theirs
        r = redirect(go)
        r.set_cookie("me", me, max_age=12 * 3600, samesite="Lax")   # one shift
        return r
    return render_template("who.html", nurses=rules.load_config()["nurses"], next=request.args.get("next", ""))


COLORS = {"pain": "#e07b00", "mood": "#5b2bb5", "sleep": "#1f4bbf"}
RANGES = {"pain": (0, 10), "mood": (1, 5), "sleep": (0, 10)}


def chart(p, m, cfg):
    """Small SVG line chart of one metric across the week, with the usual level and alert line."""
    W, H, L, R, T, B = 340, 150, 30, 10, 12, 26
    dates = ["2026-12-0%d" % i for i in range(1, 8)]
    extra = sorted({c.date for c in p["checkins"]} - set(dates))
    dates += extra
    lo, hi = RANGES[m]
    x = lambda i: L + (W - L - R) * (i / max(1, len(dates) - 1))
    y = lambda v: T + (H - T - B) * (1 - (v - lo) / (hi - lo))
    u = p["baseline"][m]
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{m} by day">']
    for v in range(lo, hi + 1, 1 if hi - lo <= 5 else 2):
        out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#eef0f3"/>'
                   f'<text x="{L-6}" y="{y(v)+4:.1f}" font-size="12" text-anchor="end" fill="#8a94a0">{v}</text>')
    for i, d in enumerate(dates):
        out.append(f'<text x="{x(i):.1f}" y="{H-8}" font-size="12" text-anchor="middle" fill="#8a94a0">{int(d[-2:])}</text>')
    out.append(f'<rect x="{L}" y="{T}" width="{x(2)-L:.1f}" height="{H-T-B}" fill="#f2f5fa"/>')
    if u is not None:
        lim = u + cfg["pain_up"] if m == "pain" else u - cfg["mood_down"] if m == "mood" else u - cfg["sleep_down"]
        out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(u):.1f}" y2="{y(u):.1f}" stroke="#6b7785" stroke-dasharray="4 3"/>')
        if lo <= lim <= hi:
            out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(lim):.1f}" y2="{y(lim):.1f}" stroke="#e57373" stroke-dasharray="2 3"/>')
    pts = []
    byd = {c.date: c for c in p["checkins"]}
    alerted = {r.checkin.date for r in p["alerts"] if any(a.kind == m for a in r.alerts)}
    for i, d in enumerate(dates):
        c = byd.get(d)
        v = c.value(m) if c else None
        if v is None:
            if pts:
                out.append(_poly(pts, COLORS[m]))
            pts = []
            label = "missed" if not c else "blank"
            out.append(f'<text x="{x(i):.1f}" y="{T+10}" font-size="11" text-anchor="middle" fill="#9aa3ad">{label}</text>')
            continue
        pts.append((x(i), y(v)))
    if pts:
        out.append(_poly(pts, COLORS[m]))
    for i, d in enumerate(dates):
        c = byd.get(d)
        v = c.value(m) if c else None
        if v is None:
            continue
        hot = d in alerted
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="{5 if hot else 3.5}" fill="{"#c62828" if hot else COLORS[m]}" '
                   f'stroke="#fff" stroke-width="2"><title>{d}: {rules.fmt(v)}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def _poly(pts, color):
    return ('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>'
            % (color, " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)))


app.jinja_env.globals["chart"] = chart


def _cfg_from_args(args):
    cfg = rules.load_config()
    for k in ("pain_up", "mood_down", "sleep_down"):
        v = rules._num(args.get(k))
        if v is not None and 0 < v <= 24:
            cfg[k] = v
    if args.get("sleep_in_a_row") in ("1", "2", "3", "4"):
        cfg["sleep_in_a_row"] = int(args["sleep_in_a_row"])
    return cfg


def _bar(p, a, cfg, date):
    """One alert as a picture: 0 is the patient's usual, 50 is the alert line, 100 is twice as far."""
    m = a.kind
    level = {"pain": cfg["pain_up"], "mood": cfg["mood_down"], "sleep": cfg["sleep_down"]}[m]
    usual = a.usual if a.usual is not None else p["baseline"][m]
    moved = abs(a.value - usual)
    past = moved - level
    u = " h" if m == "sleep" else ""
    return {"metric": m, "day": _day(date), "value": rules.fmt(a.value) + u, "usual": rules.fmt(usual) + u,
            "line": rules.fmt(usual + level if m == "pain" else usual - level) + u,
            "width": round(min(1.0, moved / level / 2) * 100),
            "change": f"{rules.fmt(moved)} hours less" if m == "sleep" else f"{rules.fmt(moved)} {'higher' if m == 'pain' else 'lower'}",
            "past": "exactly on the line" if past < 0.05 else f"{rules.fmt(past)}{u} past the line",
            "ref": "Before" if rules.previous_mode(cfg) else "Usual"}


def _gauge(p, m, value, date, cfg, ref=None):
    """Usual (or the check-in before) -> a value as a picture, for any colour (red, yellow or green)."""
    u = " h" if m == "sleep" else ""
    usual = p["baseline"][m] if ref is None else ref
    d = value - usual
    if abs(d) < 0.05:
        change = "same as usual" if ref is None else "same as before"
    elif m == "sleep":
        change = f"{rules.fmt(abs(d))} hours {'less' if d < 0 else 'more'}"
    else:
        change = f"{rules.fmt(abs(d))} {'higher' if d > 0 else 'lower'}"
    return {"metric": m, "day": date if not date[:4].isdigit() else _day(date), "value": rules.fmt(value) + u,
            "usual": rules.fmt(usual) + u, "change": change, "ref": "Usual" if ref is None else "Before"}


def _week_avg(cs):
    """The average of each answer over these check-ins (blank answers left out)."""
    out = {}
    for m in rules.METRICS:
        vals = [c.value(m) for c in cs if c.value(m) is not None]
        out[m] = round(sum(vals) / len(vals), 1) if vals else None
    return out


def _notes(p, cfg, read=True):
    """Why a patient without an alert is still worth a look."""
    out = [f"{rules.LABELS[w['metric']]} has almost set off an alert for {w['count']} check-ins." for w in p["watch"]]
    out += [f"A {b['metric']} alert can never happen: usual {b['metric']} is already {rules.fmt(b['usual'])}." for b in p["blind"]]
    if p["quiet"] >= cfg["quiet_days"]:
        out.append(f"No check-in for {p['quiet']} days.")
    out += [x["text"] for x in _to_read(p)] if read else []
    return out


def _helped(cases, x):
    c = cases.get(x["id"], {})
    return c.get("status") == "done" and x["date"] in c["dates"]


def _day(date):
    return f"Dec {int(date[-2:])}" if date[5:7] == "12" else date


def _to_read(p):
    """Plain words for check-ins with no alert that a nurse should still read."""
    out = []
    for x in p["read"]:
        ask = ("" if not x["skipped"] else "Skipped every question." if len(x["skipped"]) == len(rules.METRICS)
               else f"{' and '.join(x['skipped']).capitalize()} not answered.")
        text = " ".join(t for t in (f"Wrote \u201c{x['said']}\u201d" + ("" if x["said"].endswith((".", "!", "?")) else ".") if x["said"] else "", ask) if t)
        out.append({"id": p["id"], "date": x["date"], "said": x["said"], "day": _day(x["date"]), "urgent": x["urgent"], "text": text})
    return out


def _pictures(p, rs, cfg):
    """The gauges and quotes for some of a patient's alerts: the newest alert of each kind."""
    latest = {a.kind: (a, r.checkin.date) for r in rs for a in r.alerts if a.kind != "emergency"}
    return {"bars": [_bar(p, a, cfg, d) for a, d in latest.values()],
            "quotes": list(dict.fromkeys(r.checkin.symptoms for r in rs if any(a.kind == "emergency" for a in r.alerts)))}


def _new_checkins(out, sent):
    """Check-ins sent in on the patient side, newest first, with what the tool did with each."""
    rows = []
    for p in out["patients"]:
        for r in p["results"]:
            if r.checkin.source not in ("added", "arrived"):
                continue
            x = sent.get(_key(p["id"], r.checkin.date))
            look = any(y["date"] == r.checkin.date for y in p.get("read", []))
            rows.append({"id": p["id"], "date": r.checkin.date, "alert": r.alerted,
                         "what": " and ".join(LABEL_ALERT.get(a.kind, a.kind) for a in r.alerts),
                         "to": ("the lead nurse" if x["to"] == waiting.LEAD else x["to"]) if x else None, "look": look,
                         "emergency": any(a.kind == "emergency" for a in r.alerts),
                         "added": r.checkin.source == "added", "colour": p["colours"][r.checkin.date][0]})
    order = rules.arrived() or []
    pos = {k: i for i, k in enumerate(order)}
    rows.sort(key=lambda x: pos.get(("+" if x["added"] else "") + _key(x["id"], x["date"]), len(order)))
    return rows[::-1]


def _local_time(iso: str) -> str:
    """Mailpit gives times in UTC: show them in this computer's time, like 23:18."""
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def _inbox(me, nurses):
    """The alert emails in the test inbox (Mailpit) for this nurse, newest first. The lead nurse, or
    nobody picked, sees the whole team's. None if the test inbox isn't running."""
    import urllib.parse
    import urllib.request
    addr = f"{me.lower()}@test.local" if me in nurses else None
    url = (f"{MAILPIT_UI}/api/v1/search?limit=6&query=" + urllib.parse.quote(f"to:{addr}") if addr
           else f"{MAILPIT_UI}/api/v1/messages?limit=6")
    try:
        with urllib.request.urlopen(url, timeout=0.6) as r:
            d = json.loads(r.read())
    except (OSError, ValueError):
        return None
    return {"total": d.get("messages_count", d.get("total", 0)), "mine": bool(addr),
            "list": [{"subject": m["Subject"], "to": ", ".join(t["Address"] for t in m.get("To") or []),
                      "at": _local_time(m.get("Created") or ""), "url": f"{MAILPIT_UI}/view/{m['ID']}",
                      "urgent": m["Subject"].startswith("URGENT"), "read": m.get("Read", False),
                      "treated": "being treated" in m["Subject"]}
                     for m in d.get("messages", [])]}


def _next_for(me, todo):
    """The patient this nurse should take next: one emailed to them, else the most urgent waiting."""
    mine = [c for c in todo if c["status"] == "offered" and c["nurse"] == me]
    return (mine or sorted(todo, key=lambda c: c["sort"]) or [None])[0]


def _finished(case, p, dates=None):
    """A nurse pressed Done on this patient, and every alert (or the given check-ins) was part of that visit."""
    dates = [r.checkin.date for r in p["alerts"]] if dates is None else dates
    return case.get("status") == "done" and all(d in case.get("dates", []) for d in dates)


ACKS = ROOT / "data" / "acks.json"   # green (clean) check-ins a nurse has acknowledged: {key: {"by", "at"}}


def _acks() -> dict:
    return json.loads(ACKS.read_text()) if ACKS.exists() else {}


def _red_open(out, cases):
    """Red (alert) patients nobody is with yet. While there are any, yellow patients wait."""
    return [p["id"] for p in out["patients"] if p["alerts"] and cases.get(p["id"], {}).get("status") != "with"
            and not _finished(cases.get(p["id"], {}), p)]


def _emails_by_patient():
    """The newest alert email for each patient in the test inbox: {pid: {url, to, urgent}}."""
    import re
    import urllib.request
    try:
        with urllib.request.urlopen(f"{MAILPIT_UI}/api/v1/messages?limit=200", timeout=0.6) as r:
            d = json.loads(r.read())
    except (OSError, ValueError):
        return {}
    out = {}
    for m in d.get("messages", []):
        x = re.search(r"Patient (\d+)", m.get("Subject", ""))
        if x and "being treated" not in m.get("Subject", ""):
            out.setdefault(f"P{int(x.group(1)):03d}", {"url": f"{MAILPIT_UI}/view/{m['ID']}", "urgent": m["Subject"].startswith("URGENT"),
                                                        "to": ", ".join(t["Address"] for t in m.get("To") or [])})
    return out


def _small_card(p, case, dates, cfg):
    """A yellow patient: small changes, not an alert. Same card as red: circles for what changed."""
    newest = max(dates)
    r = next(x for x in p["results"] if x.checkin.date == newest)
    c, share = r.checkin, cfg.get("small_jump", 0.33) if rules.previous_mode(cfg) else cfg.get("small_change", 0.66)
    prev = rules.previous_mode(cfg)
    bars = [_gauge(p, m, c.value(m), newest, cfg, c.value(m) - r.changes[m] if prev else None) for m, sign, line in (("pain", 1, cfg["pain_up"]), ("mood", -1, cfg["mood_down"]),
                                                                       ("sleep", -1, cfg["sleep_down"]))
            if sign * r.changes.get(m, 0) >= share * line - 1e-9]
    words = any("Worrying words" in w for d in dates for w in p["colours"][d][1])
    why = list(dict.fromkeys(w.split(" (")[0] if "Worrying" not in w else "Worrying words" for d in sorted(dates, reverse=True)
                             for w in p["colours"][d][1]))[:2]
    return {"id": p["id"], "dates": dates, "bars": bars, "quotes": [c.symptoms] if words and c.symptoms else [],
            "why": [f"Small change on {len(dates)} check-in{'s' if len(dates) != 1 else ''}"] + why,
            "status": case.get("status") if case.get("status") != "done" else None, "nurse": case.get("nurse"),
            "sort": (not words, -len(dates), -int(newest.replace("-", "")), p["id"])}


def _alert_card(p, cfg, sent, case):
    keys = [_key(p["id"], r.checkin.date) for r in p["alerts"]]
    c = waiting.describe(p, [r.checkin.date for r in p["alerts"]], cfg, case.get("since"))
    c.update(_pictures(p, p["alerts"], cfg), status=case.get("status"), nurse=case.get("nurse"),
             unsent=sum(k not in sent for k in keys), dates=[r.checkin.date for r in p["alerts"]])
    return c


@app.route("/")
def index():
    """The nurse dashboard. Red = alert (emailed, take first). Yellow = small change (take when every red patient
    has a nurse). Green = clean check-in (just acknowledge)."""
    out, sent = rules.run_all(), _sent()
    cfg = out["cfg"]
    state = waiting.load(cfg)
    cases = state["cases"]
    acks, mail = _acks(), _emails_by_patient()
    red, yellow, green, done, nochk = [], [], [], [], []
    for p in out["patients"]:
        case = cases.get(p["id"], {})
        if not p["checkins"]:
            nochk.append(p["id"])
            continue
        avg = _week_avg(p["checkins"])
        greens = [_key(p["id"], d) for d, (col, _) in p["colours"].items() if col == "green"]
        if p["alerts"] and not _finished(case, p):
            c = _alert_card(p, cfg, sent, case)
            c.update(colour="red", mail=mail.get(p["id"]), tag="Emergency" if c["level"] == 1 else
                     "2 or more alerts" if c["level"] == 2 else "1 alert")
            red.append(c)
        elif p["small"] and not _finished(case, p, p["small"]):
            c = _small_card(p, case, p["small"], cfg)
            c.update(colour="yellow", tag="Small change")
            yellow.append(c)
        else:
            last = p["checkins"][-1].date
            r_last = p["results"][-1]
            if rules.previous_mode(cfg):
                bars = [_gauge(p, m, r_last.checkin.value(m), last, cfg, r_last.checkin.value(m) - r_last.changes[m])
                        for m in rules.METRICS if m in r_last.changes]
            else:
                bars = [_gauge(p, m, avg[m], "Week avg", cfg) for m in rules.METRICS if avg[m] is not None and p["baseline"][m] is not None]
            c = {"id": p["id"], "bars": bars,
                 "quotes": [], "status": None, "nurse": None,
                 # A nurse who helped this patient has seen their clean check-ins up to that visit.
                 "keys": [k for k in greens if k not in acks and not (case.get("status") == "done" and case.get("dates")
                                                                     and k.split("|")[1] <= max(case["dates"]))],
                 "why": [f"{len(p['checkins'])} check-in{'s' if len(p['checkins']) != 1 else ''}, latest {_day(last)}"]}
            if p["alerts"] or p["small"]:
                c.update(colour="red" if p["alerts"] else "yellow", tag="Helped", helped_by=case.get("known_by"))
            else:
                c.update(colour="green", tag="Clean")
            if c["keys"]:
                c["colour"], c["tag"] = "green", "Clean"
                green.append(c)
            else:
                seen = [acks[k] for k in greens if k in acks]
                c["done"] = (f"Helped by {c['helped_by']}" if c.get("helped_by") else
                             f"Acknowledged by {seen[-1]['by']} at {seen[-1]['at']}" if seen else "Done")
                done.append(c)
        c["avg"] = avg
    red.sort(key=lambda c: (c["status"] == "with", c["sort"]))
    yellow.sort(key=lambda c: (c["status"] == "with", c["sort"]))
    red_todo = [c for c in red if c["status"] != "with"]
    yellow_todo = [c for c in yellow if c["status"] != "with"]
    with_now = [c for c in red + yellow if c["status"] == "with"]
    total = len(out["patients"])
    parts = [("em", "red: alert", [c["id"] for c in red]), ("yel", "yellow: small change", [c["id"] for c in yellow]),
             ("okay", "green: clean, to acknowledge", [c["id"] for c in green]),
             ("seen", "done (helped or acknowledged)", [c["id"] for c in done]), ("none", "no check-in yet", nochk)]
    ring, at = [], 0
    for key, name, who in parts:
        n = len(who)
        ring.append({"key": key, "name": name, "n": n, "who": who, "at": round(at / total * 100, 2), "len": round(max(0, n / total * 100 - 1), 2)})
        at += n
    green_new = green
    me = _me()
    me_nurse = me in state["nurses"]
    me_busy = waiting.nurse_case(state, me)[0] if me_nurse and not state["nurses"][me]["free"] else None
    me_next = _next_for(me, red_todo) or (sorted(yellow_todo, key=lambda c: c["sort"]) or [None])[0]
    team = [{"id": n, "busy": not v["free"] or cases.get(waiting.nurse_case(state, n)[0], {}).get("status") == "with"}
            for n, v in state["nurses"].items()]
    return render_template("index.html", red=red_todo, yellow=yellow_todo, with_now=with_now, green=green, done=done, ring=ring, total=total, team=team,
                           need_n=len(red_todo) + len(yellow_todo), unsent=sum(c.get("unsent", 0) for c in red),
                           flash=request.args.get("msg"), me_next=me_next, red_first=bool(red_todo), two_day=rules.previous_mode(cfg),
                           new=_new_checkins(out, sent), inbox=_inbox(me, state["nurses"]),
                           me_helped=state["nurses"].get(me, {}).get("helped", 0), me_nurse=me_nurse, me_busy=me_busy)


@app.route("/ack", methods=["POST"])
def ack():
    """A nurse acknowledges green (clean) check-ins: seen, nothing to do."""
    me = _me()
    if not me:
        return redirect(url_for("who", next="/"))
    with waiting.LOCK:
        acks = _acks()
        for k in request.form.getlist("key"):
            acks.setdefault(k, {"by": me, "at": datetime.now().strftime("%H:%M")})
        ACKS.write_text(json.dumps(acks, indent=1))
    n = len(request.form.getlist("key"))
    pids = sorted({k.split("|")[0] for k in request.form.getlist("key")})
    return redirect(url_for("index", msg=f"Acknowledged {', '.join(pids)}: {n} clean check-in{'s' if n != 1 else ''}.") + "#green")


@app.route("/working")
def working():
    out = rules.run_all()
    sent = _sent()
    alert_rows = []
    for p in out["patients"]:
        for r in p["alerts"]:
            alert_rows.append({"p": p, "r": r, "sent": sent.get(_key(p["id"], r.checkin.date))})
    alert_rows.sort(key=lambda x: (-max(100 if a.kind == "emergency" else 10 + abs(a.change or 0)
                                        for a in x["r"].alerts), x["r"].checkin.date))
    return render_template("working.html", out=out, alert_rows=alert_rows, flash=request.args.get("msg"))


@app.route("/patient/<pid>")
def patient(pid):
    out = rules.run_all()
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    if not p:
        return redirect(url_for("index"))
    sent = _sent()
    state = waiting.load(out["cfg"])
    case = state["cases"].get(pid, {})
    read = [x for x in _to_read(p) if not _helped(state["cases"], x)]
    # Done, with nothing new since: nobody needs to accept this patient again.
    new = bool(read) or bool(p["small"] and not _finished(case, p, p["small"])) or (not _finished(case, p) and any(_key(pid, r.checkin.date) not in sent
                                                        or r.checkin.date not in case.get("dates", []) for r in p["alerts"]))
    return render_template("patient.html", p=p, case=case, nurses=state["nurses"], helping={c["nurse"]: k for k, c in state["cases"].items() if c["status"] == "with"}, can_accept=case.get("status") != "with" and
                           (new or case.get("status") in ("waiting", "offered")), sent=sent, key=_key, cfg=out["cfg"], flash=request.args.get("msg"),
                           monitor=monitor.look(pid), notes=_notes(p, out["cfg"]), read=read,
                           colour="red" if p["alerts"] and not _finished(case, p) else "yellow" if p["small"] and not _finished(case, p, p["small"]) else "green",
                           red_open=[x for x in _red_open(out, state["cases"]) if x != pid],
                           card=_alert_card(p, out["cfg"], sent, waiting.load(out["cfg"])["cases"].get(pid, {})) if p["alerts"] else None)


def _email(out, only=None):
    """Sends one email for each alert not sent yet, most urgent patient first. Returns (sent, errors)."""
    todo = {}
    with SENDING:
        sent = _sent()
        for p in out["patients"]:
            rs = [r for r in p["alerts"] if _key(p["id"], r.checkin.date) not in sent
                  and only in (None, _key(p["id"], r.checkin.date))]
            if rs:
                todo[p["id"]] = (p, rs, waiting.describe(p, [r.checkin.date for r in rs], out["cfg"]))
        # First alert of every patient, most urgent first. Then their later alerts, which go to the same nurse.
        order = sorted(todo.values(), key=lambda x: x[2]["sort"])
        jobs = [(p, rs[0]) for p, rs, _ in order] + [(p, r) for p, rs, _ in order for r in rs[1:]]
        n, errors = 0, []
        for (p, r), s in zip(jobs, summarize_all([facts_for(p, r) for p, r in jobs])):
            k = _key(p["id"], r.checkin.date)
            with waiting.LOCK:
                before = waiting.load(out["cfg"])
                nurse = waiting.assign_alert(out, p["id"], r.checkin.date)
                try:
                    send(build(p, r, s, nurse))
                except OSError as e:
                    waiting.undo_alert(out, before)
                    errors.append(f"{k}: {e}")
                    break  # the inbox is down, so the rest would fail too
            sent[k] = {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "to": nurse, "summary": s["text"],
                       "source": s["source"], "checks": s["checks"], "attempts": s["attempts"],
                       "alerts": [a.kind for a in r.alerts]}
            SENT.parent.mkdir(exist_ok=True)
            SENT.write_text(json.dumps(sent, indent=2))
            n += 1
    return n, errors


def _to_play(out):
    """The sample check-ins whose alert hasn't been emailed yet, in the order the tool emails them:
    the first alert of each patient, most urgent patient first, then their later alerts."""
    sent, todo = _sent(), []
    for p in out["patients"]:
        rs = [r for r in p["alerts"] if _key(p["id"], r.checkin.date) not in sent]
        if rs:
            todo.append((waiting.describe(p, [r.checkin.date for r in rs], out["cfg"])["sort"], p, rs))
    todo.sort(key=lambda x: x[0])
    jobs = [(p, rs[0]) for _, p, rs in todo] + [(p, r) for _, p, rs in todo for r in rs[1:]]
    return [{"key": _key(p["id"], r.checkin.date), "id": p["id"], "date": r.checkin.date,
             "what": " and ".join(LABEL_ALERT.get(a.kind, a.kind) for a in r.alerts)} for p, r in jobs]


LABEL_ALERT = {"emergency": "emergency words", "pain": "pain up", "mood": "mood down", "sleep": "short sleep"}


def _mail_message(n, errors):
    msg = f"Sent {n} alert email(s) to the test inbox."
    if errors:
        msg += " Could not reach the test inbox (is Mailpit running?): " + errors[0]
    return msg


@app.route("/send", methods=["POST"])
def send_all():
    only = request.form.get("only")
    n, errors = _email(rules.run_all(), only)
    if request.headers.get("X-Typing") and only:
        # "Write summary and send" on a patient page: stay on the page, the browser types the summary out.
        x = _sent().get(only)
        return jsonify(ok=bool(x) and not errors, msg=friendly(_mail_message(n, errors)),
                       summary=friendly(x["summary"]) if x else "", source=SOURCE_LABEL.get(x["source"], "") if x else "",
                       to=("the lead nurse" if x["to"] == waiting.LEAD else friendly(x["to"])) if x else "")
    if only and _back(""):
        return redirect(_back("") + "?msg=" + _mail_message(n, errors).replace(" ", "+"))
    return redirect(url_for("index", msg=_mail_message(n, errors)) + "#alerts")


# ------------------------------------------------------------ nurses

def _card(out, s, pid, now=None):
    """One patient, in as few words as possible."""
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    c = s["cases"].get(pid)
    if not p or not c:
        return None
    d = waiting.describe(p, c["dates"], out["cfg"], c["since"], now)
    d["emergency_date"] = next((r.checkin.date for r in p["alerts"] if r.checkin.date in c["dates"]
                                and any(a.kind == "emergency" for a in r.alerts)), None)
    d["date"] = d["emergency_date"] or max(c["dates"])   # an emergency always stays on top
    d["lines"] = waiting.plain_words(p, d["date"])
    d.update(_pictures(p, [r for r in p["alerts"] if r.checkin.date == d["date"]], out["cfg"]))
    said = [x["said"] or x["text"] for x in _to_read(p) if x["date"] in c["dates"] and x["urgent"]]
    d["quotes"] = d["quotes"] or said
    d["ask"] = [x["text"] for x in _to_read(p) if x["date"] in c["dates"] and not x["urgent"]]
    d["status"], d["nurse"] = c["status"], c["nurse"]
    d["monitor"] = monitor.way(pid)
    return d


@app.route("/nurse/<nurse>")
def nurse_screen(nurse):
    """Old link from alert emails: each nurse's home is now the dashboard."""
    if (away := _not_you(nurse)):
        return away
    return redirect(url_for("index"))



@app.route("/nurses")
def nurses():
    if (away := _not_you(LEAD_ID)):   # the board is for the lead nurse; a nurse goes to their own screen
        return away
    out = rules.run_all()
    s = waiting.load(out["cfg"])
    team = [{"id": n, "free": v["free"], "helped": v["helped"], "card": _card(out, s, waiting.nurse_case(s, n)[0])}
            for n, v in s["nurses"].items()]
    line = [_card(out, s, d["id"]) for d in waiting.in_line(s, out)]
    return render_template("nurses.html", team=team, line=line, cfg=out["cfg"], flash=request.args.get("msg"),
                           done=[pid for pid, c in s["cases"].items() if c["status"] == "done"])


@app.route("/patient/<pid>/accept", methods=["POST"])
def patient_accept(pid):
    nurse = request.form.get("nurse", "")
    if (away := _not_you(nurse)):   # a nurse can accept only for themselves; the lead nurse can assign anyone
        return away
    out = rules.run_all()
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    red_open = _red_open(out, waiting.load(out["cfg"])["cases"])
    if p and pid not in red_open and not p["alerts"] and red_open:
        msg = (f"Red first: {', '.join(red_open)} {'has' if len(red_open) == 1 else 'have'} an alert and no nurse yet. "
               f"Yellow patients like {pid} can be taken when every red patient has a nurse.")
        return redirect(url_for("nurses" if request.form.get("next") == "/nurses" else "index", msg=msg))
    ok = waiting.accept(out, nurse, pid)
    told = ok and _announce(out, pid, nurse)
    everyone = " Every nurse was emailed that you are treating them." if told else ""
    if request.form.get("next") == "/nurses":   # "Assign to" on the nurse board
        msg = f"{pid} assigned to {nurse}.{everyone}" if ok else f"Not assigned. {nurse or 'That nurse'} is busy, or someone is already helping {pid}."
        return redirect(url_for("nurses", msg=msg))
    if request.form.get("next") == "/":   # "Take" on the dashboard
        c = waiting.load(rules.load_config())["cases"].get(pid) or {}
        return redirect(url_for("index", msg=f"You took {pid}.{everyone}" if ok else f"Too late: {c['nurse']} already took {pid}."
                                if c.get("status") == "with" and c.get("nurse") != nurse else "Finish your patient first: press Done, then take the next one."))
    if ok:
        return redirect(url_for("index", msg=f"You took {pid}.{everyone}"))
    if request.form.get("next", "").startswith("/nurse/"):   # "Take" on a nurse's own list
        c = waiting.load(rules.load_config())["cases"].get(pid) or {}
        msg = (f"Too late: {c['nurse']} already took {pid}." if c.get("status") == "with" and c.get("nurse") != nurse
               else "Finish your patient first: press Done, then take the next one.")
        return redirect(url_for("index", msg=msg))
    return redirect(url_for("patient", pid=pid, msg="Not accepted. That nurse is busy, or someone is already helping."))


def _announce(out, pid, nurse):
    """A red patient was just taken: email every nurse who is treating them. Best effort: the take stands
    even if the test inbox is down."""
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    if not p or not p["alerts"]:
        return False
    try:
        mailer.send(mailer.build_taken(p, nurse, out["cfg"]["nurses"]))
        return True
    except OSError:
        return False


@app.route("/nurse/<nurse>/take", methods=["POST"])
def nurse_take(nurse):
    if (away := _not_you(nurse)):
        return away
    out, pid = rules.run_all(), request.form.get("patient", "")
    if waiting.take(out, nurse, pid):
        _announce(out, pid, nurse)
    return redirect(url_for("index"))


def _back(default):
    """Where to go after a button: the page it was pressed on (a local path only), or `default`."""
    nxt = request.form.get("next", "")
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else default


@app.route("/nurse/<nurse>/done", methods=["POST"])
def nurse_done(nurse):
    if (away := _not_you(nurse)):
        return away
    waiting.done(rules.run_all(), nurse)
    return redirect(_back(url_for("index")))


@app.route("/nurse/<nurse>/pass", methods=["POST"])
def nurse_pass(nurse):
    if (away := _not_you(nurse)):
        return away
    waiting.pass_on(rules.run_all(), nurse)
    return redirect(_back(url_for("index")))


@app.route("/reset", methods=["POST"])
def reset():
    rules.clear_added()
    waiting.clear()
    monitor.clear()
    if SENT.exists():
        SENT.unlink()
    rules.set_arrived([])
    if ACKS.exists():
        ACKS.unlink()
    msg = "Reset: the nurse dashboard is empty. Send check-ins on the patient side and watch them arrive."
    return redirect(_back(url_for("index")) + "?msg=" + msg.replace(" ", "+"))


@app.route("/more", methods=["POST"])
def more():
    """Turns the 10 extra made-up patients (P011 to P020) on or off. The brief's sample file is never changed."""
    on = request.form.get("on") == "1"
    rules.set_more(on)
    return redirect(url_for("index", msg="10 made-up patients added (Patient 11 to 20)." if on
                            else "Back to the brief's 10 sample patients."))


def _after_checkin(new, pid, date):
    """A new check-in arrived. If it sets off an alert, email it straight away. Returns what happened, in words,
    and whether it alerted."""
    k = _key(pid, date)
    hit = any(k == _key(p["id"], r.checkin.date) for p in new["patients"] for r in p["alerts"])
    look = any(x["date"] == date for p in new["patients"] if p["id"] == pid for x in p["read"])
    if hit and k in _sent():
        x = _sent()[k]
        to = "the lead nurse" if x["to"] == waiting.LEAD else x["to"]
        return f"It's an alert. It was already emailed to {to} earlier (one email per alert), so check Mailpit.", True
    if hit:
        n, errors = _email(new, k)
        x = _sent().get(k)
        to = "the lead nurse" if x and x["to"] == waiting.LEAD else (x or {}).get("to", "")
        return (f"It set off an alert, so the tool emailed {to}: \u201c{x['summary']}\u201d" if x and not errors
                else _mail_message(n, errors)), True
    col = next((p["colours"].get(date, ("green", []))[0] for p in new["patients"] if p["id"] == pid), "green")
    if col == "yellow":
        return ("Yellow: a small change, not an alert, so no email. It shows on the nurse dashboard in yellow, "
                "for a nurse to take once every red patient has a nurse."), False
    return "Green: clean, no alert, so no email. It shows on the nurse dashboard in green for a nurse to acknowledge.", False


def _sample_plan(cfg):
    """One card per patient for the patient side: their week in the sample file, its average, and the one
    colour the brief's rules give that patient (the worst check-in: any alert makes the patient red)."""
    people, checkins, _ = rules.load_data(extra=ROOT / "data" / "none.json", gate=False)
    sent = rules.arrived()
    sent = set(sent) if sent is not None else None
    rows = []
    for pid in sorted(people):
        cs = [c for c in checkins if c.patient == pid]
        base, results = rules.evaluate_patient(cs, cfg)
        cols = {r.checkin.date: rules.colour(r, base, cfg) for r in results}
        if rules.previous_mode(cfg):
            # The last 2 days decide the colour; emergency words stay red. Jumps earlier in the week are listed.
            last = results[-1]
            colour = ("red" if last.alerted or any(a.kind == "emergency" for r in results for a in r.alerts)
                      else cols[last.checkin.date][0])
            why = [f"{_day(d)}: {w}" for d, (c, ws) in cols.items() if c in ("red", "yellow") for w in ws][:3]
        else:
            colour = "red" if any(c == "red" for c, _ in cols.values()) else "yellow" if any(c == "yellow" for c, _ in cols.values()) else "green"
            why = [f"{_day(d)}: {w}" for d, (c, ws) in cols.items() if c == colour for w in ws][:3]
        keys = [_key(pid, c.date) for c in cs]
        left = [k for k in keys if sent is not None and k not in sent]
        f = rules.fmt
        lines = []
        if rules.previous_mode(cfg):
            lines = [f"pain up {f(cfg['pain_up'])}", f"mood down {f(cfg['mood_down'])}", f"sleep down {f(cfg['sleep_down'])} h"]
            base = {m: cs[-2].value(m) if len(cs) > 1 else None for m in rules.METRICS}   # shown as "before"
        elif base["pain"] is not None:
            v = base["pain"] + cfg["pain_up"]
            lines.append(f"pain {f(v)}+" if v <= 10 else "pain can't alert")
        if not rules.previous_mode(cfg) and base["mood"] is not None:
            v = base["mood"] - cfg["mood_down"]
            lines.append(f"mood {f(v)} or less" if v >= 1 else "mood can't alert")
        if not rules.previous_mode(cfg) and base["sleep"] is not None:
            lines.append(f"sleep {f(base['sleep'] - cfg['sleep_down'])} h or less twice")
        rows.append({"id": pid, "about": people[pid], "base": base, "avg": _week_avg(cs), "colour": colour, "why": why,
                     "prev": rules.previous_mode(cfg), "last2": [(c.date, c) for c in cs[-2:]],
                     "emergency": any(a.kind == "emergency" for r in results for a in r.alerts),
                     "n": len(cs), "left": left, "sent": len(cs) - len(left) if sent is not None else len(cs),
                     "missed": [d for d in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05",
                                            "2026-12-06", "2026-12-07") if d not in {c.date for c in cs}],
                     "lines": lines, "counts": {k: sum(c == k for c, _ in cols.values()) for k in ("red", "yellow", "green")}})
    return {"rows": rows, "on": sent is not None, "left": sum(len(r["left"]) for r in rows),
            "total": sum(r["n"] for r in rows)}


@app.route("/arrive", methods=["POST"])
def arrive():
    """A patient sends their week of sample check-ins (or every patient does). They arrive in date order, so
    the first ones make the usual level; each one is checked by the rules, and every red alert is emailed."""
    cfg = rules.load_config()
    plan = _sample_plan(cfg)
    who = request.form.getlist("patient")
    rows = [r for r in plan["rows"] if r["left"] and ("all" in who or r["id"] in who)]
    if not plan["on"] or not rows:
        return redirect(url_for("add", msg="Nothing to send: that week is already sent. Reset to start again.") + "#grid")
    told = []
    with waiting.LOCK:
        for r in rows:
            reds = []
            for k in r["left"]:   # one at a time, in date order: each check-in is "today" when it arrives
                rules.mark_arrived(k)
                text, hit = _after_checkin(rules.run_all(), *k.split("|"))
                if hit:
                    x = _sent().get(k)
                    reds.append(("the lead nurse" if x and x["to"] == waiting.LEAD else (x or {}).get("to", "?")))
            told.append((r, reds))
        final = {p["id"]: p for p in rules.run_all()["patients"]}
        for r, _ in told:   # the colour the patient ends the week with (the last 2 days decide)
            fp = final.get(r["id"])
            if fp and rules.previous_mode(cfg):
                r["colour"] = "red" if fp["alerts"] else "yellow" if fp["small"] else "green"
    if len(told) == 1:
        r, reds = told[0]
        word = {"red": "Red", "yellow": "Yellow", "green": "Green"}[r["colour"]]
        msg = (f"{r['id']} sent their week ({len(r['left'])} check-ins). "
               + (f"{len(reds)} red alert{'s' if len(reds) != 1 else ''} emailed to {', '.join(dict.fromkeys(reds))} as they arrived. " if reds else "")
               + f"Now {word}: "
               + ("an alert on the newest check-in." if r["colour"] == "red"
                  else "a small change, not an alert, so no email. Shows on the nurse dashboard in yellow." if r["colour"] == "yellow"
                  else "clean, no email. Shows on the nurse dashboard in green to acknowledge."))
    else:
        n_red = sum(len(reds) for _, reds in told)
        msg = (f"{len(told)} patients sent their week. {n_red} red alert{'s' if n_red != 1 else ''} emailed as they arrived. Now: "
               f"{sum(r['colour'] == 'red' for r, _ in told)} red, "
               f"{sum(r['colour'] == 'yellow' for r, _ in told)} yellow, {sum(r['colour'] == 'green' for r, _ in told)} green. See the nurse dashboard.")
    return redirect(url_for("add", msg=msg) + "#grid")


@app.route("/add", methods=["GET", "POST"])
def add():
    out = rules.run_all()
    entry, problems = None, []
    if request.method == "POST":
        f = request.form
        entry = {"patient": f.get("patient", ""), "date": f.get("date", "").strip(), "mood": f.get("mood") or None,
                 "pain": f.get("pain") or None, "sleep": f.get("sleep") or None,
                 "symptoms": f.get("symptoms", "")}
        # Checked against the whole week (sent or not), so a day can't be added twice.
        people, every, _ = rules.load_data(gate=False)
        problems = rules.entry_problems(entry, people, every, out["cfg"])
        if not problems:
            pid = entry["patient"]
            with waiting.LOCK:
                # The patient's earlier days arrive first (red ones are emailed as they arrive), so the new
                # check-in has a day before it to be compared with.
                sent = set(rules.arrived() or [])
                first = [_key(pid, c.date) for c in every if c.patient == pid and c.source != "added"
                         and c.date < entry["date"] and _key(pid, c.date) not in sent]
                if rules.arrived() is not None:
                    for k in first:
                        rules.mark_arrived(k)
                        _after_checkin(rules.run_all(), *k.split("|"))
                rules.add_checkin(entry)
                rules.mark_arrived("+" + _key(pid, entry["date"]))
                text, _ = _after_checkin(rules.run_all(), pid, entry["date"])
            sent_first = (f"{pid}'s earlier check-ins ({len(first)}) were sent first, so this one has a day before it. "
                          if first and rules.arrived() is not None else "")
            return redirect(url_for("add", msg="Saved. " + sent_first + text))
    # The day after each patient's newest check-in (sent or not): the date the form suggests.
    _, every, _ = rules.load_data(gate=False)
    newest = {}
    for c in every:
        newest[c.patient] = max(newest.get(c.patient, c.date), c.date)
    nextday = {pid: (datetime.strptime(d, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d") for pid, d in newest.items()}
    presets = [
        {"label": "Emergency, and skipped the pain question", "patient": "P001", "date": "2026-12-08",
         "mood": "4", "pain": "", "sleep": "7", "symptoms": "Chest pain when climbing stairs"},
        {"label": "Says \u201cno chest pain\u201d (still alerts, to be safe)", "patient": "P002",
         "date": "2026-12-08", "mood": "5", "pain": "2", "sleep": "7.5", "symptoms": "No chest pain today, feeling good"},
        {"label": "Can\u2019t breathe", "patient": "P006", "date": "2026-12-08",
         "mood": "2", "pain": "10", "sleep": "6", "symptoms": "Can\u2019t breathe properly when the pain spikes"},
        {"label": "Says \u201cI\u2019m dying\u201d", "patient": "P004", "date": "2026-12-08",
         "mood": "3", "pain": "", "sleep": "6.5", "symptoms": "I think I\u2019m dying"},
    ]
    for x in presets:
        x["date"] = nextday.get(x["patient"], x["date"])
    return render_template("add.html", nextday=nextday, more_on=rules.more_on(), plan=_sample_plan(out["cfg"]), cfg=out["cfg"], flash=request.args.get("msg"), patients=[p["id"] for p in sorted(out["patients"], key=lambda x: x["id"])],
                           presets=presets, entry=entry, problems=problems), 400 if problems else 200


@app.route("/levels")
def levels():
    default = rules.run_all()
    cfg = _cfg_from_args(request.args)
    test = rules.run_all(cfg)
    d = {p["id"]: p for p in default["patients"]}
    rows = []
    for p in sorted(test["patients"], key=lambda x: x["id"]):
        old = {r.checkin.date: [a.kind for a in r.alerts] for r in d[p["id"]]["alerts"]}
        new = {r.checkin.date: [a.kind for a in r.alerts] for r in p["alerts"]}
        rows.append({"id": p["id"], "about": p["about"], "old": old, "new": new,
                     "gained": sorted(set(new) - set(old)), "lost": sorted(set(old) - set(new))})
    return render_template("levels.html", cfg=cfg, default=default["cfg"], rows=rows,
                           n_old=default["n_alerts"], n_new=test["n_alerts"])


@app.route("/monitor/<pid>.json")
def monitor_json(pid):
    if pid not in {p["id"] for p in rules.run_all()["patients"]}:
        return jsonify(error="no such patient"), 404
    return jsonify(disclaimer=DISCLAIMER, **monitor.look(pid))


@app.route("/monitor/<pid>", methods=["POST"])
def monitor_mode(pid):
    if pid in {p["id"] for p in rules.run_all()["patients"]}:
        monitor.set_mode(pid, request.form.get("mode", ""))
    return redirect(url_for("patient", pid=pid) + "#monitor")


@app.route("/fool", methods=["GET", "POST"])
def fool():
    """Anyone can try to get a false summary past the checker. Nothing here is saved or emailed."""
    out = rules.run_all()
    alerts = {f"{p['id']} {r.checkin.date}": (p, r) for p in out["patients"] for r in p["alerts"]}
    key = request.values.get("alert")
    if key not in alerts:
        key = "P005 2026-12-05" if "P005 2026-12-05" in alerts else next(iter(alerts), None)
    if key is None:
        return redirect(url_for("quality"))
    p, r = alerts[key]
    f = facts_for(p, r)
    true = template_summary(f)
    path = ROOT / "data" / "eval_results.json"
    if path.exists():
        for c in json.loads(path.read_text(encoding="utf-8"))["ai"]["cases"]:
            if c["key"] == key and not check_summary(c["text"], f):
                true = c["text"]
    tricks, seen = [{"name": "The true summary", "text": true}], set()
    for name, text in broken_copies(true, f):
        if name not in seen and name not in ("wrong patient", "wrong date"):
            seen.add(name)
            tricks.append({"name": name.capitalize(), "text": text})
    text = request.form.get("text", "")[:2000] if request.method == "POST" else true
    problems = check_summary(text, f) if request.method == "POST" else None
    return render_template("fool.html", alerts=sorted(alerts), key=key, text=text, problems=problems, tricks=tricks,
                           facts=[a.text for a in r.alerts], missing=r.missing)


@app.route("/guide")
def guide():
    """The project guide. Its levels, results and test scores come from the tool, so they stay true.
    Always the brief's ten patients, without check-ins added in a demo."""
    cfg = rules.load_config()
    people, checkins, _ = rules.load_data(extra=ROOT / "data" / "none.json", gate=False)
    ten = []
    for pid in sorted(people)[:10]:
        base, results = rules.evaluate_patient([c for c in checkins if c.patient == pid], cfg)
        ten.append({"id": pid, "base": base, "hits": [(_day(r.checkin.date), " and ".join("emergency words" if a.kind == "emergency" else a.kind
                                                      for a in r.alerts)) for r in results if r.alerted]})
    ids = {p["id"] for p in ten}
    # The worked example: P005's sleep, from the first check-ins to the one that set off the alert.
    f, mine = rules.fmt, [c for c in checkins if c.patient == "P005"]
    base, results = rules.evaluate_patient(mine, cfg)
    r = next((r for r in results if any(a.kind == "sleep" for a in r.alerts)), results[4])
    drop = base["sleep"] - r.checkin.sleep
    lows = [x for x in results[:r.index] if x.changes.get("sleep", 0) <= -cfg["sleep_down"] + 1e-9]
    eg = {"first": [f(c.sleep) for c in mine[:cfg["baseline_checkins"]] if c.sleep is not None], "usual": f(base["sleep"]),
          "today": f(r.checkin.sleep), "change": f(-drop).replace("-", "\u2212"), "drop": f(drop), "over": drop >= cfg["sleep_down"] - 1e-9,
          "streak": ", ".join(f"{_day(x.checkin.date)}: {f(x.checkin.sleep)} h" for x in lows)
                    + f" = {len(lows)} low in a row, " + ("ALERT" if any(a.kind == "sleep" for a in r.alerts) else "no alert")}
    path = ROOT / "data" / "eval_results.json"
    res = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    summary = next((c["text"] for c in (res or {}).get("ai", {}).get("cases", []) if c["key"] == "P005 2026-12-05"), "")
    # The team page shows only on a computer that has this private file. It is never pushed: no names in the entry.
    private = ROOT / "data" / "team.json"
    team = json.loads(private.read_text(encoding="utf-8")) if private.exists() else None
    return render_template("guide.html", cfg=cfg, ten=ten, res=res, team=team, summary=summary, eg=eg,
                           n_checkins=sum(c.patient in ids for c in checkins),
                           n_alerts=sum(len(p["hits"]) for p in ten), n_people=sum(bool(p["hits"]) for p in ten))


@app.route("/quality")
def quality():
    path = ROOT / "data" / "eval_results.json"
    res = json.loads(path.read_text()) if path.exists() else None
    return render_template("quality.html", res=res, sent=_sent())
