"""Alert rules. The rules decide who gets an alert. AI only writes the summary.

All rules come from the "Read first" and "Alerts" tabs of the sample data:
  * Usual level = average of the patient's first three check-ins (blank answers left out).
  * Every check-in after those three is compared with the usual level.
  * Pain alert:  pain is PAIN_UP or more above usual.
  * Mood alert:  mood is MOOD_DOWN or more below usual.
  * Sleep alert: sleep is SLEEP_DOWN or more hours below usual, two check-ins in a row
                 (the last two check-ins the patient did that have a sleep answer).
  * Emergency:   symptoms include a listed word or phrase, on any day (baseline days too).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
DATA_XLSX = ROOT / "data" / "sample_data.xlsx"
EXTRA_JSON = ROOT / "data" / "extra_checkins.json"
MORE_XLSX = ROOT / "data" / "more_data.xlsx"   # 10 more made-up patients, P011 to P020 (make_more_data.py)
MORE_ON = ROOT / "data" / "more_on"            # this file exists = "More made-up patients" is turned on


def more_on() -> bool:
    return MORE_ON.exists() and MORE_XLSX.exists()


def set_more(on: bool):
    """Turns the extra made-up patients on or off. The brief's sample file is never changed."""
    if on:
        MORE_ON.write_text("on\n")
    elif MORE_ON.exists():
        MORE_ON.unlink()
# This file exists = "one at a time" mode: a sample check-in only counts once it was sent on the patient
# side. It lists the check-ins sent so far ("P005|2026-12-01"), in the order they arrived.
ARRIVED = ROOT / "data" / "arrived.json"


def arrived() -> list[str] | None:
    """The sample check-ins sent so far, in order, or None when every sample check-in counts."""
    return json.loads(ARRIVED.read_text()) if ARRIVED.exists() else None


def set_arrived(keys: list[str] | None):
    if keys is None:
        if ARRIVED.exists():
            ARRIVED.unlink()
    else:
        ARRIVED.write_text(json.dumps(keys, indent=1))


def mark_arrived(key: str):
    keys = arrived()
    if keys is not None and key not in keys:
        set_arrived(keys + [key])


CONFIG_JSON = ROOT / "config.json"

METRICS = ("mood", "pain", "sleep")
LABELS = {"mood": "Mood", "pain": "Pain", "sleep": "Sleep"}
UNITS = {"mood": "", "pain": "", "sleep": " h"}

DEFAULT_CONFIG = {
    "pain_up": 3,
    "mood_down": 2,
    "sleep_down": 2.5,
    "sleep_in_a_row": 2,
    "baseline_checkins": 3,
    "small_change": 0.66,   # yellow: a change at least this share of the way to an alert line (not an alert, no email)
    # "usual": the brief's rule (each check-in against the average of the first 3).
    # "previous": the last 2 days (each check-in against the check-in before it): big jump = red, small = yellow.
    "compare_to": "usual",
    "small_jump": 0.33,     # with "previous": yellow = a jump at least this share of the red jump
    "emergency_words": ["chest pain", "can't breathe", "fainted"],
    "nurses": ["N1", "N2", "N3"],
    "raise_after_min": 60,
    "overdue_min": 120,
    "overdue_emergency_min": 10,
    "quiet_days": 2,
    "look_words": ["heart attack", "stroke", "seizure", "dying", "die", "died", "dead", "death", "kill myself", "killing myself", "suicide", "suicidal", "hurt myself", "end my life", "overdose", "overdosed", "poison", "passed out", "pass out", "blacked out", "collapsed", "unconscious", "faint", "fainting", "not breathing", "can't breath", "trouble breathing", "hard to breathe", "short of breath", "choking", "chest hurts", "chest tightness", "chest pressure", "bleeding", "blood", "can't move", "can't feel", "can't wake", "can't see", "can't speak", "help me", "need help", "emergency", "911", "ambulance", "hospital"],
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_JSON.exists():
        cfg.update(json.loads(CONFIG_JSON.read_text(encoding="utf-8")))
    return cfg


# ---------------------------------------------------------------- data

@dataclass
class CheckIn:
    patient: str
    date: str
    mood: float | None
    pain: float | None
    sleep: float | None
    symptoms: str
    source: str = "sample"  # "sample", "arrived" (sent one at a time on the patient side) or "added"

    def value(self, m: str):
        return getattr(self, m)


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_data(xlsx: Path = DATA_XLSX, extra: Path = EXTRA_JSON, gate: bool = True):
    """Returns (patients: {id: about}, checkins: [CheckIn], problems: [str]).
    With "More made-up patients" on, the extra file is read too (only for the real sample file).
    In "one at a time" mode (gate), a sample check-in is left out until it was sent on the patient side."""
    sent = set(arrived() or []) if gate and xlsx == DATA_XLSX and arrived() is not None else None
    patients: dict[str, str] = {}
    checkins: list[CheckIn] = []
    problems: list[str] = []
    files = [xlsx] + ([MORE_XLSX] if xlsx == DATA_XLSX and more_on() else [])
    for f in files:
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        where = "" if f == xlsx else f"{f.name} "
        for row in list(wb["Patients"].iter_rows(values_only=True))[1:]:
            if row and row[0]:
                patients.setdefault(str(row[0]).strip(), str(row[1] or "").strip())
        for i, row in enumerate(list(wb["Check-ins"].iter_rows(values_only=True))[1:], start=2):
            if not row or not row[0]:
                continue
            pid, date, mood, pain, sleep, sym = (list(row) + [None] * 6)[:6]
            pid = str(pid).strip()
            date = str(date)[:10]
            if sent is not None and f"{pid}|{date}" not in sent:
                continue
            c = CheckIn(pid, date, _num(mood), _num(pain), _num(sleep), str(sym or "").strip(),
                        "sample" if sent is None else "arrived")
            for m in METRICS:
                if c.value(m) is None:
                    problems.append(f"{where}Row {i}: {pid} {date} has no {m} answer, left out (not counted as 0).")
            checkins.append(c)

    if extra.exists():
        for d in json.loads(extra.read_text()):
            checkins.append(CheckIn(d["patient"], d["date"], _num(d.get("mood")), _num(d.get("pain")),
                                    _num(d.get("sleep")), (d.get("symptoms") or "").strip(), "added"))

    checkins.sort(key=lambda c: (c.patient, c.date))
    return patients, checkins, problems


LIMITS = {"mood": (1, 5), "pain": (0, 10), "sleep": (0, 24)}


def entry_problems(entry: dict, patients: dict, checkins: list[CheckIn], cfg: dict) -> list[str]:
    """Checks a new check-in before it is saved, so a typing mistake can't break the tool
    or quietly change a patient's usual level."""
    pid, date = entry["patient"], entry["date"]
    if pid not in patients:
        return [f"There is no patient {pid or '(blank)'}."]
    out = []
    try:
        if datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d") != date:
            raise ValueError
    except ValueError:
        out.append("The date must look like 2026-12-08.")
    else:
        mine = sorted(c.date for c in checkins if c.patient == pid)
        n = cfg["baseline_checkins"]
        if date in mine:
            out.append(f"{pid} already has a check-in on {date}. Each patient has one check-in a day, so pick another date.")
        elif len(mine) >= n and date < mine[n - 1]:
            out.append(f"{date} is before {pid}'s first {n} check-ins ended, so it would change the usual level.")
    for m, (lo, hi) in LIMITS.items():
        raw = entry.get(m)
        if raw in (None, ""):
            continue
        v = _num(raw)
        if v is None or not lo <= v <= hi:
            out.append(f"{LABELS[m]} must be a number from {lo} to {hi}, or blank.")
    return out


def add_checkin(entry: dict, extra: Path = EXTRA_JSON):
    rows = json.loads(extra.read_text()) if extra.exists() else []
    rows.append(entry)
    extra.write_text(json.dumps(rows, indent=2))


def clear_added(extra: Path = EXTRA_JSON):
    if extra.exists():
        extra.unlink()


# ---------------------------------------------------------------- rules

def _norm(text: str) -> str:
    """Lower case, every apostrophe look-alike as ', hyphens as spaces."""
    t = re.sub("[\u2019\u2018\u02bc\u2032\u00b4`]", "'", text.lower())
    t = re.sub("[-\u2010\u2011]", " ", t)
    return re.sub(r"\s+", " ", t)


def find_look_words(symptoms: str, words) -> list[str]:
    """Worrying words that are NOT in the given rules. Whole words only, so "studying" is not "dying".
    They never set off an alert or an email. The dashboard only asks a nurse to read the message."""
    t = _norm(symptoms).replace("cannot", "can't").replace("can not", "can't").replace("cant ", "can't ")
    return [w for w in words if re.search(rf"(?<!\w){re.escape(_norm(w))}(?!\w)", t)]


def to_read(results, cfg: dict) -> list[dict]:
    """Check-ins a nurse should read: worrying words on any day (also when only a number set off the alert),
    or a question skipped in the newest check-in. Emergency alerts are left out: they already come first."""
    out = []
    for i, r in enumerate(results):
        c = r.checkin
        if any(a.kind == "emergency" for a in r.alerts):
            continue
        words = find_look_words(c.symptoms, cfg["look_words"])
        skipped = [m for m in METRICS if c.value(m) is None] if i == len(results) - 1 and not r.alerted else []
        if words or skipped:
            # Answered nothing but wrote something: treat it as urgent whatever the words are.
            urgent = bool(words) or (len(skipped) == len(METRICS) and bool(c.symptoms))
            out.append({"date": c.date, "words": words, "said": c.symptoms, "skipped": skipped, "urgent": urgent})
    return out


NEGATIONS = ("no ", "not ", "without ", "denies ", "never ")


def find_emergency(symptoms: str, words) -> list[dict]:
    """Every listed phrase found in the text. Also flags a negation right before it
    ("no chest pain") so the nurse can read it. The alert still fires: the rule says
    'includes the phrase', and missing a real emergency is worse than an extra email."""
    t = _norm(symptoms)
    hits = []
    for w in words:
        wn = _norm(w)
        variants = {wn, wn.replace("'", ""), wn.replace("can't", "cannot"), wn.replace("can't", "can not")}
        for v in variants:
            i = t.find(v)
            if i >= 0:
                before = t[max(0, i - 10):i]
                hits.append({"phrase": w, "negated": any(before.endswith(n) for n in NEGATIONS)})
                break
    return hits


@dataclass
class Alert:
    kind: str           # pain / mood / sleep / emergency
    text: str           # plain description built by code
    value: float | None = None
    usual: float | None = None
    change: float | None = None
    previous: dict | None = None   # sleep: the earlier check-in of the pair
    phrase: str | None = None
    negated: bool = False


@dataclass
class Result:
    checkin: CheckIn
    index: int                 # 1-based check-in number for this patient
    is_baseline: bool
    alerts: list[Alert] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    changes: dict = field(default_factory=dict)   # metric -> value - usual

    @property
    def alerted(self):
        return bool(self.alerts)


def r1(x):
    return None if x is None else round(x + 0.0, 1)


def fmt(x):
    if x is None:
        return "blank"
    x = round(x, 1)
    return str(int(x)) if x == int(x) else f"{x:.1f}"


def baseline(cs: list[CheckIn], n: int) -> dict:
    first = cs[:n]
    out = {}
    for m in METRICS:
        vals = [c.value(m) for c in first if c.value(m) is not None]
        out[m] = (sum(vals) / len(vals)) if vals else None
        out[m + "_n"] = len(vals)
    return out


def previous_mode(cfg) -> bool:
    return cfg.get("compare_to", "usual") == "previous"


def _evaluate_previous(cs: list[CheckIn], cfg: dict):
    """The last-2-days rule: each check-in against the check-in before it. A big jump the wrong way
    (pain up by pain_up, mood down by mood_down, sleep down by sleep_down hours) is an alert (red).
    Emergency words are an alert on any day."""
    base = baseline(cs, cfg["baseline_checkins"])
    results: list[Result] = []
    last: dict = {}
    for i, c in enumerate(cs, start=1):
        r = Result(c, i, i == 1)
        r.missing = [m for m in METRICS if c.value(m) is None]
        for hit in find_emergency(c.symptoms, cfg["emergency_words"]):
            note = " (written with a negation, please read it)" if hit["negated"] else ""
            r.alerts.append(Alert("emergency", f'Symptoms include "{hit["phrase"]}"{note}: "{c.symptoms}"',
                                  phrase=hit["phrase"], negated=hit["negated"]))
        for m, sign, line in (("pain", 1, cfg["pain_up"]), ("mood", -1, cfg["mood_down"]), ("sleep", -1, cfg["sleep_down"])):
            v, u = c.value(m), last.get(m)
            if v is None or u is None:
                continue
            r.changes[m] = v - u
            if sign * (v - u) >= line - 1e-9:
                unit = " h" if m == "sleep" else ""
                r.alerts.append(Alert(m, f"{LABELS[m]} {fmt(v)}{unit}, previous check-in {fmt(u)}{unit} "
                                         f"({'up' if v > u else 'down'} {fmt(abs(v - u))}{unit})", v, r1(u), r1(v - u)))
        for m in METRICS:
            if c.value(m) is not None:
                last[m] = c.value(m)
        results.append(r)
    return base, results


def evaluate_patient(cs: list[CheckIn], cfg: dict):
    if previous_mode(cfg):
        return _evaluate_previous(cs, cfg)
    n = cfg["baseline_checkins"]
    base = baseline(cs, n)
    results: list[Result] = []
    sleep_low_streak: list[CheckIn] = []
    for i, c in enumerate(cs, start=1):
        r = Result(c, i, i <= n)
        r.missing = [m for m in METRICS if c.value(m) is None]
        for hit in find_emergency(c.symptoms, cfg["emergency_words"]):
            note = " (written with a negation, please read it)" if hit["negated"] else ""
            r.alerts.append(Alert("emergency", f'Symptoms include "{hit["phrase"]}"{note}: "{c.symptoms}"',
                                  phrase=hit["phrase"], negated=hit["negated"]))
        if not r.is_baseline:
            for m in METRICS:
                v, u = c.value(m), base[m]
                if v is not None and u is not None:
                    r.changes[m] = v - u
            p, u = c.pain, base["pain"]
            if p is not None and u is not None and p - u >= cfg["pain_up"] - 1e-9:
                r.alerts.append(Alert("pain", f"Pain {fmt(p)}, usual {fmt(u)} (up {fmt(p - u)})", p, r1(u), r1(p - u)))
            mo, u = c.mood, base["mood"]
            if mo is not None and u is not None and u - mo >= cfg["mood_down"] - 1e-9:
                r.alerts.append(Alert("mood", f"Mood {fmt(mo)}, usual {fmt(u)} (down {fmt(u - mo)})", mo, r1(u), r1(mo - u)))
            s, u = c.sleep, base["sleep"]
            if s is not None and u is not None:
                if u - s >= cfg["sleep_down"] - 1e-9:
                    sleep_low_streak.append(c)
                else:
                    sleep_low_streak = []
                k = cfg["sleep_in_a_row"]
                if len(sleep_low_streak) >= k:
                    prev = sleep_low_streak[-2] if k >= 2 else None
                    prevtxt = f"; previous check-in {prev.date}: {fmt(prev.sleep)} h" if prev else ""
                    r.alerts.append(Alert("sleep", f"Sleep {fmt(s)} h, usual {fmt(u)} h (down {fmt(u - s)} h), "
                                                   f"{k} check-ins in a row{prevtxt}", s, r1(u), r1(s - u),
                                          previous={"date": prev.date, "sleep": prev.sleep} if prev else None))
        results.append(r)
    return base, results


def colour(r, base, cfg) -> tuple[str, list[str]]:
    """Red, yellow or green for one check-in, with the reasons in plain words.
    Red = the brief's rules set off an alert (emailed). Yellow = no alert, but a small change: at least
    `small_change` of the way to an alert line, a blank answer, or worrying words (not emailed).
    Green = clean: nothing past those lines."""
    c = r.checkin
    if r.alerted:
        return "red", [a.text for a in r.alerts]
    why = []
    prev = previous_mode(cfg)
    share = cfg.get("small_jump", 0.33) if prev else cfg.get("small_change", 0.66)
    if not r.is_baseline:
        for m, sign, line, unit in (("pain", 1, cfg["pain_up"], ""), ("mood", -1, cfg["mood_down"], ""),
                                    ("sleep", -1, cfg["sleep_down"], " h")):
            d = sign * r.changes.get(m, 0)
            if d >= share * line - 1e-9:
                more = f", {cfg['sleep_in_a_row']} in a row" if m == "sleep" else ""
                if prev:
                    why.append(f"{LABELS[m]} {fmt(c.value(m))}{unit}, {'up' if sign > 0 else 'down'} {fmt(d)}{unit} from the "
                               f"check-in before (red at {fmt(line)}{unit})")
                else:
                    why.append(f"{LABELS[m]} {fmt(c.value(m))}{unit}, {fmt(d)}{unit} {'above' if sign > 0 else 'below'} usual "
                               f"{fmt(base[m])}{unit} (alert at {fmt(line)}{unit}{more})")
    why += [f"{LABELS[m]} left blank" for m in r.missing]
    words = find_look_words(c.symptoms, cfg["look_words"])
    if words:
        why.append(f"Worrying words: \u201c{c.symptoms}\u201d")
    return ("yellow", why) if why else ("green", [])


def watchlist(base, results, cfg) -> list[dict]:
    """Slow changes the rules miss: 2+ check-ins in a row at 2/3 of an alert level, no alert."""
    out = []
    lim = {"pain": cfg["pain_up"] * 2 / 3, "mood": cfg["mood_down"] * 2 / 3, "sleep": cfg["sleep_down"] * 2 / 3}
    sign = {"pain": 1, "mood": -1, "sleep": -1}
    for m in METRICS:
        run = []
        for r in results:
            if r.is_baseline or m not in r.changes:
                continue
            fired = any(a.kind == m for a in r.alerts)
            if sign[m] * r.changes[m] >= lim[m] - 1e-9 and not fired:
                run.append(r)
            else:
                if len(run) >= 2:
                    out.append({"metric": m, "from": run[0].checkin.date, "to": run[-1].checkin.date,
                                "count": len(run), "worst": max(sign[m] * x.changes[m] for x in run)})
                run = []
        if len(run) >= 2:
            out.append({"metric": m, "from": run[0].checkin.date, "to": run[-1].checkin.date,
                        "count": len(run), "worst": max(sign[m] * x.changes[m] for x in run)})
    return out


SCALE = {"pain": (0, 10), "mood": (1, 5), "sleep": (0, 24)}


def blind_spots(base: dict, cfg: dict) -> list[dict]:
    """Rules that can never fire for this patient, because the alert level is off the scale."""
    need = {"pain": (1, cfg["pain_up"]), "mood": (-1, cfg["mood_down"]), "sleep": (-1, cfg["sleep_down"])}
    out = []
    for m, (sign, step) in need.items():
        if base[m] is None:
            continue
        level, (lo, hi) = base[m] + sign * step, SCALE[m]
        if level > hi + 1e-9 or level < lo - 1e-9:
            out.append({"metric": m, "usual": base[m], "needs": level, "end": hi if sign > 0 else lo})
    return out


def quiet_days(cs: list[CheckIn], newest: str) -> int:
    """Days since this patient's last check-in, counted to the newest check-in from anyone."""
    if not cs:
        return 0
    return (datetime.strptime(newest, "%Y-%m-%d") - datetime.strptime(cs[-1].date, "%Y-%m-%d")).days


def urgency(results) -> float:
    """Sort key: emergencies first, then how far past each alert level, most recent counts."""
    score = 0.0
    for r in results:
        for a in r.alerts:
            score += 100 if a.kind == "emergency" and not a.negated else 50 if a.kind == "emergency" else 10 + abs(a.change or 0)
    return score


def run_all(cfg: dict | None = None):
    cfg = cfg or load_config()
    patients, checkins, problems = load_data()
    by: dict[str, list[CheckIn]] = {p: [] for p in patients}
    for c in checkins:
        by.setdefault(c.patient, []).append(c)
    newest = max((c.date for c in checkins), default="")
    report = []
    for pid, cs in by.items():
        base, results = evaluate_patient(cs, cfg)
        days = {c.date for c in cs}
        post = [r for r in results if not r.is_baseline]
        peak = {}
        for m, pick in (("pain", max), ("mood", min), ("sleep", min)):
            vals = [r.changes[m] for r in post if m in r.changes]
            peak[m] = pick(vals) if vals else None
        report.append({
            "id": pid,
            "about": patients.get(pid, ""),
            "checkins": cs,
            "baseline": base,
            "results": results,
            "alerts": [r for r in results if r.alerted],
            "watch": watchlist(base, results, cfg),
            "peak": peak,
            "urgency": urgency(results),
            "blind": blind_spots(base, cfg),
            "quiet": quiet_days(cs, newest),
            "read": to_read(results, cfg),
            "colours": {r.checkin.date: colour(r, base, cfg) for r in results},
            "missed_days": [d for d in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
                                        "2026-12-05", "2026-12-06", "2026-12-07") if d not in days and d <= newest],
        })
    for p in report:
        p["small"] = [d for d, (col, _) in p["colours"].items() if col == "yellow"]
        if previous_mode(cfg) and p["results"]:
            # The last 2 days decide: only the newest check-in counts, except emergency words, which stay
            # until a nurse has seen the patient.
            newest = p["results"][-1]
            p["alerts"] = [r for r in p["alerts"] if r is newest or any(a.kind == "emergency" for a in r.alerts)]
            p["small"] = [d for d in p["small"] if d == newest.checkin.date and not newest.alerted]
            p["urgency"] = urgency(p["alerts"])
    report.sort(key=lambda p: (-p["urgency"], p["id"]))
    return {"cfg": cfg, "patients": report, "problems": problems,
            "n_checkins": len(checkins), "n_alerts": sum(len(p["alerts"]) for p in report)}


if __name__ == "__main__":
    out = run_all()
    for p in sorted(out["patients"], key=lambda p: p["id"]):
        b = p["baseline"]
        print(p["id"], "usual:", {m: fmt(b[m]) for m in METRICS}, "watch:", p["watch"])
        for r in p["alerts"]:
            print("   ", r.checkin.date, "|", " + ".join(a.text for a in r.alerts))
    print("alerts:", out["n_alerts"], "| problems:", *out["problems"], sep="\n  ")
