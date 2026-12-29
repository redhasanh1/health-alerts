"""Health Alerts dashboard. Run: python run.py, then open http://localhost:5050"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from flask import Flask, redirect, render_template, request, url_for

from . import rules
from .ai import DISCLAIMER, MODEL, facts_for, have_ai, summarize
from .mailer import SOURCE_LABEL, build, send

ROOT = Path(__file__).resolve().parent.parent
SENT = ROOT / "data" / "sent.json"
MAILPIT_UI = "http://localhost:8025"

app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))


def _sent():
    return json.loads(SENT.read_text()) if SENT.exists() else {}


def _key(pid, date):
    return f"{pid}|{date}"


@app.context_processor
def inject():
    return {"DISCLAIMER": DISCLAIMER, "fmt": rules.fmt, "LABELS": rules.LABELS, "METRICS": rules.METRICS,
            "MAILPIT_UI": MAILPIT_UI, "have_ai": have_ai(), "MODEL": MODEL, "SOURCE_LABEL": SOURCE_LABEL}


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
                   f'<text x="{L-6}" y="{y(v)+4:.1f}" font-size="10" text-anchor="end" fill="#8a94a0">{v}</text>')
    for i, d in enumerate(dates):
        out.append(f'<text x="{x(i):.1f}" y="{H-8}" font-size="10" text-anchor="middle" fill="#8a94a0">{int(d[-2:])}</text>')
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
            out.append(f'<text x="{x(i):.1f}" y="{T+10}" font-size="9" text-anchor="middle" fill="#9aa3ad">{label}</text>')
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


@app.route("/")
def index():
    out = rules.run_all()
    sent = _sent()
    alert_rows = []
    for p in out["patients"]:
        for r in p["alerts"]:
            alert_rows.append({"p": p, "r": r, "sent": sent.get(_key(p["id"], r.checkin.date))})
    alert_rows.sort(key=lambda x: (-max(100 if a.kind == "emergency" else 10 + abs(a.change or 0)
                                        for a in x["r"].alerts), x["r"].checkin.date))
    return render_template("index.html", out=out, alert_rows=alert_rows, flash=request.args.get("msg"))


@app.route("/patient/<pid>")
def patient(pid):
    out = rules.run_all()
    p = next((x for x in out["patients"] if x["id"] == pid), None)
    if not p:
        return redirect(url_for("index"))
    sent = _sent()
    return render_template("patient.html", p=p, sent=sent, key=_key, cfg=out["cfg"])


@app.route("/send", methods=["POST"])
def send_all():
    out = rules.run_all()
    sent = _sent()
    n_new, errors = 0, []
    only = request.form.get("only")
    for p in out["patients"]:
        for r in p["alerts"]:
            k = _key(p["id"], r.checkin.date)
            if only and k != only:
                continue
            if k in sent and not request.form.get("resend"):
                continue
            f = facts_for(p, r)
            s = summarize(f)
            try:
                send(build(p, r, s))
            except OSError as e:
                errors.append(f"{k}: {e}")
                continue
            sent[k] = {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "summary": s["text"],
                       "source": s["source"], "checks": s["checks"], "attempts": s["attempts"],
                       "alerts": [a.kind for a in r.alerts]}
            n_new += 1
    SENT.parent.mkdir(exist_ok=True)
    SENT.write_text(json.dumps(sent, indent=2))
    msg = f"Sent {n_new} alert email(s) to the test inbox."
    if errors:
        msg += " Could not reach the test inbox (is Mailpit running?): " + "; ".join(errors[:2])
    return redirect(url_for("index", msg=msg) + "#alerts")


@app.route("/reset", methods=["POST"])
def reset():
    rules.clear_added()
    if SENT.exists():
        SENT.unlink()
    return redirect(url_for("index", msg="Reset: added check-ins and the sent log were cleared."))


@app.route("/add", methods=["GET", "POST"])
def add():
    out = rules.run_all()
    entry, problems = None, []
    if request.method == "POST":
        f = request.form
        entry = {"patient": f.get("patient", ""), "date": f.get("date", "").strip(), "mood": f.get("mood") or None,
                 "pain": f.get("pain") or None, "sleep": f.get("sleep") or None,
                 "symptoms": f.get("symptoms", "")}
        problems = rules.entry_problems(entry, {p["id"]: p["about"] for p in out["patients"]},
                                        [c for p in out["patients"] for c in p["checkins"]], out["cfg"])
        if not problems:
            rules.add_checkin(entry)
            return redirect(url_for("patient", pid=entry["patient"]) + "#latest")
    presets = [
        {"label": "Emergency words, missing pain answer", "patient": "P001", "date": "2026-12-08",
         "mood": "4", "pain": "", "sleep": "7", "symptoms": "Chest pain when climbing stairs"},
        {"label": "Negated phrase (still alerts, flagged for the nurse)", "patient": "P002",
         "date": "2026-12-08", "mood": "5", "pain": "2", "sleep": "7.5", "symptoms": "No chest pain today, feeling good"},
        {"label": "Pain jump, curly apostrophe in text", "patient": "P006", "date": "2026-12-08",
         "mood": "2", "pain": "10", "sleep": "6", "symptoms": "Can\u2019t breathe properly when the pain spikes"},
    ]
    return render_template("add.html", patients=[p["id"] for p in sorted(out["patients"], key=lambda x: x["id"])],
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


@app.route("/quality")
def quality():
    path = ROOT / "data" / "eval_results.json"
    res = json.loads(path.read_text()) if path.exists() else None
    return render_template("quality.html", res=res, sent=_sent())
