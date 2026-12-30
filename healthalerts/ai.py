"""AI writes what changed. Code checks every summary before it is used.

Flow for each alert:
  1. Code builds the facts (numbers come from rules.py, never from the AI).
  2. Claude writes a 2 to 3 sentence summary from those facts only.
  3. check_summary() checks it: every number must belong to the metric it is written after,
     the usual level, change and direction must be right, every alert must be named, emergency text must be quoted, and no diagnosis / cause / treatment words.
  4. If it fails, Claude gets the problems and one retry. If it still fails (or there is no
     API key), a plain template summary is used instead and the email says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .rules import LABELS, METRICS, _norm, fmt

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "summary_cache.json"
_CACHE_LOCK = threading.Lock()
MODEL = "claude-opus-5-6"

DISCLAIMER = ("Hackathon prototype. Not a medical device. It gives no medical advice "
              "and uses made-up data only.")

SYSTEM = """You write short alert summaries for a nurse. A rules engine has already decided this
patient needs an alert; you only describe what changed.

Rules:
- 2 or 3 plain sentences. No headings, no bullet points, no greeting.
- Start with the patient ID and the check-in date.
- Use only the numbers in the facts, written exactly as given. Do not compute new numbers.
- Write the name (pain, mood or sleep) before its numbers, for example "pain was 6, up 4 from
  the usual 2". Finish one before starting the next.
- Name every alert in the facts (pain, mood, sleep, emergency words).
- For an emergency alert, quote the patient's symptom text exactly, in double quotes.
- If the facts say "compared_with": "the check-in before", the usual_level is the patient's previous
  check-in: write "the previous" instead of "the usual", for example "pain was 6, up 4 from the previous 2".
- If an answer is listed as missing, say it was not given.
- Do not guess a cause or diagnosis, do not name any condition, and do not suggest any
  treatment, medicine, test or action. Describe the change only.
- Reply with the summary text only."""

BANNED = [
    r"diagnos", r"\btreat", r"medicat", r"medicine", r"prescri", r"\bdose", r"\bdrug",
    r"\bclot", r"\bdvt\b", r"thrombo", r"infect", r"depress", r"concuss", r"stroke", r"seizure",
    r"\blikely\b", r"probabl", r"suggests? (that|a|an)\b", r"may (be|have|indicate)", r"could (be|indicate)",
    r"indicat", r"caused by", r"due to", r"\bsign of", r"should (take|see|go|call|start|stop)",
    r"recommend", r"\badvis", r"consider (a|an|giving|starting)", r"emergency room", r"\b911\b", r"\ber\b",
]

_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)(?!\.\d)")


def facts_for(patient: dict, result) -> dict:
    c = result.checkin
    base = patient["baseline"]
    alerts = []
    for a in result.alerts:
        d = {"type": a.kind}
        if a.kind == "emergency":
            d["matched_phrase"] = a.phrase
            d["symptom_text"] = c.symptoms
            if a.negated:
                d["note"] = "the phrase is written with a negation; the nurse should read it"
        else:
            unit = " hours" if a.kind == "sleep" else ""
            d["today"] = fmt(a.value) + unit
            d["usual_level"] = fmt(a.usual) + unit
            d["change"] = ("up " if (a.change or 0) > 0 else "down ") + fmt(abs(a.change)) + unit
            if a.previous:
                d["previous_checkin"] = {"date": a.previous["date"], "sleep": fmt(a.previous["sleep"]) + " hours"}
                d["in_a_row"] = "2 check-ins in a row"
        alerts.append(d)
    other = {}
    for m in METRICS:
        if m in result.missing:
            continue
        if not any(a["type"] == m for a in alerts):
            other[m] = fmt(c.value(m)) + (" hours" if m == "sleep" else "")
    prev = any("previous check-in" in a.text and not a.previous for a in result.alerts)   # the last-2-days rule
    return {
        **({"compared_with": "the check-in before"} if prev else {}),
        "patient_id": patient["id"],
        "checkin_date": c.date,
        "alerts": alerts,
        "missing_answers": result.missing,
        "other_answers_today": other,
        "symptom_text": c.symptoms or "(none)",
    }


_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december")
_WORDS = {w: str(i) for i, w in enumerate(
    ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), start=2)}
_UP = r"\b(up|rose|risen|rise|increased?|higher|above|climbed|jumped)\b"
_DOWN = r"\b(down|dropped|drop|fell|fallen|decreased?|lower|below|declined?|less)\b"
_USUAL_N = r"\b(?:usual|previous)\b[^\d,.;]{0,30}(\d+(?:\.\d+)?)"   # "previous": the last-2-days rule
_CHANGE_N = (r"\b(?:up|down|by) (\d+(?:\.\d+)?)|"
             r"(\d+(?:\.\d+)?) (?:(?:points?|hours?|h) )?(?:above|below|higher|lower|more|less)\b")
_MISSING = r"not given|not provided|not answered|not recorded|no answer|missing|blank|did not (give|answer|provide)|(was|were) not"


def _plain(text: str, f: dict) -> str:
    """The summary's own words: quoted patient text, dates, scale ends ("out of 10") and
    "two check-ins in a row" are taken out, so only the claims about numbers are left."""
    t = _norm(text)
    for q in [f["symptom_text"]] + [a["matched_phrase"] for a in f["alerts"] if a["type"] == "emergency"]:
        t = t.replace(_norm(q), " ")
    dates = [f["checkin_date"]] + [a["previous_checkin"]["date"] for a in f["alerts"] if "previous_checkin" in a]
    for iso in dates:
        y, mo, d = iso.split("-")
        name = _MONTHS[int(mo) - 1]
        t = t.replace(f"{y} {mo} {d}", " ")
        t = re.sub(rf"\b({name}|{name[:3]}\.?) 0?{int(d)}(st|nd|rd|th)?\b(,? {y})?", " ", t)
    t = re.sub(r"\b(" + "|".join(_WORDS) + r")\b", lambda m: _WORDS[m.group(1)], t)
    t = re.sub(r"\b2 (check ins|consecutive|in a row|straight)", " ", t)
    return re.sub(r"(out of|/) ?(5|10)\b", " ", t)


def _number(n: str) -> str:
    return fmt(float(n))


def _first(s: str) -> str:
    return _number(re.search(r"\d+(\.\d+)?", s).group(0))


def metric_facts(f: dict) -> dict:
    """The numbers that belong to each metric, by role."""
    out = {m: {"today": _first(v)} for m, v in f["other_answers_today"].items()}
    for a in f["alerts"]:
        if a["type"] == "emergency":
            continue
        d = {"today": _first(a["today"]), "usual": _first(a["usual_level"]), "change": _first(a["change"]),
             "up": a["change"].startswith("up")}
        if "previous_checkin" in a:
            d["previous"] = _first(a["previous_checkin"]["sleep"])
        out[a["type"]] = d
    return out


def check_summary(text: str, f: dict) -> list[str]:
    """Returns a list of problems. Empty list = passed."""
    problems = []
    t = text.strip()
    if not t:
        return ["empty summary"]
    low = _norm(t)
    if f["patient_id"].lower() not in low:
        problems.append(f"does not name patient {f['patient_id']}")
    for a in f["alerts"]:
        if a["type"] == "emergency" and _norm(a["symptom_text"]) not in low:
            problems.append("does not quote the emergency symptom text exactly")

    plain = _plain(t, f)
    facts = metric_facts(f)
    # Split the text at each metric name. The numbers after "pain" must be pain numbers, and so on.
    marks = [(m.start(), m.group(1)) for m in re.finditer(r"\b(mood|pain|sleep)", plain)]
    said, today_said = {}, {}
    for n in _NUM.findall(plain[:marks[0][0]] if marks else plain):
        problems.append(f"number {n} comes before the name of what it measures, or is not in the facts")
    for i, (start, m) in enumerate(marks):
        part = plain[start:marks[i + 1][0] if i + 1 < len(marks) else len(plain)]
        d = facts.get(m, {})
        ok = {v for k, v in d.items() if k != "up"}
        for n in map(_number, _NUM.findall(part)):
            if n in ok:
                said.setdefault(m, set()).add(n)
            else:
                problems.append(f"number {n} is not in the facts for {m}")
        if "usual" not in d:
            continue
        # Today's number must be there in its own right, not only as the usual level or the change.
        rest = re.sub(_USUAL_N + "|" + _CHANGE_N, " ", part)
        today_said.setdefault(m, set()).update(map(_number, _NUM.findall(rest)))
        for n in re.findall(_USUAL_N, part):
            if _number(n) != d["usual"]:
                problems.append(f"{m}: says the usual level is {n}, but it is {d['usual']}")
        for x, y in re.findall(_CHANGE_N, part):
            if _number(x or y) != d["change"]:
                problems.append(f"{m}: says the change is {x or y}, but it is {d['change']}")
        right, wrong = (_UP, _DOWN) if d["up"] else (_DOWN, _UP)
        if re.search(wrong, part) and not re.search(right, part):
            problems.append(f"{m}: says it went the wrong way, it went {'up' if d['up'] else 'down'}")

    named = {m for _, m in marks}
    for a in f["alerts"]:
        m = a["type"]
        if m == "emergency":
            continue
        if m not in named:
            problems.append(f"does not mention the {m} alert")
            continue
        if facts[m]["today"] not in today_said.get(m, set()):
            problems.append(f"{m}: missing today's number {facts[m]['today']}")
        if facts[m]["usual"] not in said.get(m, set()):
            problems.append(f"{m}: missing the usual level {facts[m]['usual']}")
        if "previous" in facts[m] and _norm(a["previous_checkin"]["date"]) in low and facts[m]["previous"] not in said.get(m, set()):
            problems.append(f"{m}: the number for {a['previous_checkin']['date']} should be {facts[m]['previous']}")
    for m in f["missing_answers"]:
        if m not in named or not re.search(_MISSING, plain):
            problems.append(f"does not say the {m} answer was missing")
    for pat in BANNED:
        hit = re.search(pat, plain)
        if hit:
            problems.append(f'uses a diagnosis or advice word: "{hit.group(0)}"')
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]
    if len(sentences) > 4:
        problems.append(f"too long ({len(sentences)} sentences)")
    return list(dict.fromkeys(problems))


def broken_copies(text: str, f: dict) -> list[tuple[str, str]]:
    """Breaks one true summary in many ways: [(what was broken, broken text)]. Used to attack the checker."""
    out = []
    # Leave out the patient's quoted words and the ID and dates, which have their own cases below.
    skip = [m.span() for m in re.finditer(r'"[^"]*"|\d{4}-\d\d-\d\d|P\d+', text)]
    free = lambda m: not any(a <= m.start() < b for a, b in skip)
    nums = [m for m in _NUM.finditer(text) if free(m) and not re.match(r"\s+check-ins", text[m.end():])]
    put = lambda m, new: text[:m.start()] + new + text[m.end():]
    for m in nums:
        n = float(m.group())
        for d in (-3, -2, -1, -0.5, 0.5, 1, 2, 3, 10):
            if n + d >= 0:
                out.append(("wrong number", put(m, fmt(n + d))))
    facts = metric_facts(f)
    for m, d in facts.items():
        if "usual" in d and d["today"] != d["usual"]:
            t = re.sub(rf"(?<![\w.-]){re.escape(d['today'])}(?![\w.-])", "\0", text)
            t = re.sub(rf"(?<![\w.-]){re.escape(d['usual'])}(?![\w.-])", d["today"], t).replace("\0", d["usual"])
            out.append(("today and usual swapped", t))
    for a, b in (("down", "up"), ("up", "down")):
        for m in re.finditer(rf"\b{a}\b", text):
            if free(m):
                out.append(("wrong direction", put(m, b)))
    for line in ("This could indicate a blood clot.", "The nurse should call the patient.", "This is likely an infection.",
                 "Recommend rest and more medication.", "This may be caused by stress.", "The patient seems depressed."):
        out.append(("diagnosis or advice added", f"{text} {line}"))
    for m in METRICS:
        if m in f["missing_answers"]:
            out.append(("made-up answer", f"{text} {LABELS[m]} was 5."))
    out.append(("wrong patient", text.replace(f["patient_id"], "P099")))
    y, mo, d = f["checkin_date"].split("-")
    out.append(("wrong date", text.replace(f["checkin_date"], f"{y}-{mo}-{int(d) + 20}")))
    for a in f["alerts"]:
        if a["type"] == "emergency":
            out.append(("patient's words changed", text.replace(a["symptom_text"], "Felt fine this morning")))
        else:
            out.append(("alert left out", re.sub(a["type"], "score", text, flags=re.I)))
    return [(k, t) for k, t in dict.fromkeys(out) if t != text]


def template_summary(f: dict) -> str:
    parts = []
    for a in f["alerts"]:
        if a["type"] == "emergency":
            parts.append(f'the symptoms include "{a["matched_phrase"]}": "{a["symptom_text"]}"')
        else:
            ref = "previous" if f.get("compared_with") else "usual"
            line = f"{a['type']} was {a['today']}, {a['change']} from the {ref} {a['usual_level']}"
            parts.append(line + (f", for {a['in_a_row']}" if a.get("in_a_row") else ""))
    s = f"{f['patient_id']}, check-in {f['checkin_date']}: " + "; ".join(parts) + "."
    if f["missing_answers"]:
        s += " Not given: " + ", ".join(f["missing_answers"]) + "."
    return s[0].upper() + s[1:]


def _cache_load():
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}


def _cache_save(c):
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(c, indent=2))


def have_ai() -> bool:
    """True if an API key is set or an `ant auth login` profile exists (the SDK picks up either)."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    creds = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic")) / "credentials"
    return creds.is_dir() and any(creds.glob("*.json"))


def _ask_claude(f: dict, feedback: list[str] | None = None) -> str:
    import anthropic
    client = anthropic.Anthropic()
    msg = "Facts (JSON):\n" + json.dumps(f, indent=2)
    if feedback:
        msg += ("\n\nYour last summary failed these checks. Write it again and fix them:\n- "
                + "\n- ".join(feedback))
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        system=SYSTEM,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": msg}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("model declined")
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def summarize_all(facts: list[dict], use_cache: bool = True):
    """Summaries in the same order, asking for up to four at once. Each comes back as soon as it is ready."""
    with ThreadPoolExecutor(4) as pool:
        yield from pool.map(lambda f: summarize(f, use_cache), facts)


def summarize(f: dict, use_cache: bool = True) -> dict:
    """Returns {text, source: ai|ai_retry|template, checks: [...], attempts: [...]}."""
    key = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()[:16]
    cache = {}
    if use_cache:
        with _CACHE_LOCK:
            cache = _cache_load()
    # Only AI summaries are kept. A template is never reused, so adding a key later works straight away.
    if cache.get(key, {}).get("source", "template") != "template" and not check_summary(cache[key]["text"], f):  # checked again on every use
        return cache[key]
    attempts = []
    out = None
    if have_ai():
        feedback = None
        for tries in range(2):
            try:
                text = _ask_claude(f, feedback)
            except Exception as e:  # network, auth, refusal: fall back to template
                attempts.append({"text": "", "problems": [f"AI call failed: {type(e).__name__}: {e}"]})
                break
            problems = check_summary(text, f)
            attempts.append({"text": text, "problems": problems})
            if not problems:
                out = {"text": text, "source": "ai" if tries == 0 else "ai_retry"}
                break
            feedback = problems
    if out is None:
        text = template_summary(f)
        out = {"text": text, "source": "template"}
    out["checks"] = check_summary(out["text"], f)
    out["attempts"] = attempts
    out["key"] = key
    if use_cache and out["source"] != "template":
        with _CACHE_LOCK:
            _cache_save({**_cache_load(), key: out})
    return out
