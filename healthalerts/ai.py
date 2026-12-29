"""AI writes what changed. Code checks every summary before it is used.

Flow for each alert:
  1. Code builds the facts (numbers come from rules.py, never from the AI).
  2. Claude writes a 2 to 3 sentence summary from those facts only.
  3. check_summary() checks it: every number must be one of the facts, every alert must be
     named, emergency text must be quoted, and no diagnosis / cause / treatment words.
  4. If it fails, Claude gets the problems and one retry. If it still fails (or there is no
     API key), a plain template summary is used instead and the email says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .rules import METRICS, LABELS, fmt

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "summary_cache.json"
MODEL = "claude-opus-5-6"

DISCLAIMER = ("Hackathon prototype. Not a medical device. It gives no medical advice "
              "and uses made-up data only.")

SYSTEM = """You write short alert summaries for a nurse. A rules engine has already decided this
patient needs an alert; you only describe what changed.

Rules:
- 2 or 3 plain sentences. No headings, no bullet points, no greeting.
- Start with the patient ID and the check-in date.
- Use only the numbers in the facts, written exactly as given. Do not compute new numbers.
- Name every alert in the facts (pain, mood, sleep, emergency words).
- For an emergency alert, quote the patient's symptom text exactly, in double quotes.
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
    return {
        "patient_id": patient["id"],
        "checkin_date": c.date,
        "alerts": alerts,
        "missing_answers": result.missing,
        "other_answers_today": other,
        "symptom_text": c.symptoms or "(none)",
    }


def allowed_numbers(f: dict) -> set[str]:
    nums = set()

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            nums.update(_NUM.findall(x))
    walk(f)
    # date parts in any common form, scale ends, and the patient number
    y, mo, d = f["checkin_date"].split("-")
    nums.update({y, mo, d, str(int(mo)), str(int(d)), "5", "10", "1", str(int(f["patient_id"][1:]))})
    return nums


def check_summary(text: str, f: dict) -> list[str]:
    """Returns a list of problems. Empty list = passed."""
    problems = []
    t = text.strip()
    low = t.lower()
    if not t:
        return ["empty summary"]
    if f["patient_id"].lower() not in low:
        problems.append(f"does not name patient {f['patient_id']}")
    ok = allowed_numbers(f)
    for n in _NUM.findall(t.replace(f["checkin_date"], "")):
        norm = n[:-2] if n.endswith(".0") else n
        if norm not in ok:
            problems.append(f"number {n} is not in the facts")
    for a in f["alerts"]:
        k = a["type"]
        if k == "emergency":
            if a["symptom_text"].lower().replace("\u2019", "'") not in low.replace("\u2019", "'"):
                problems.append("does not quote the emergency symptom text exactly")
        elif k not in low:
            problems.append(f"does not mention the {k} alert")
        else:
            for key in ("today", "usual_level"):
                v = a[key].split()[0]
                if v not in _NUM.findall(t):
                    problems.append(f"{k}: missing the {key.replace('_', ' ')} number {v}")
    for m in f["missing_answers"]:
        if m not in low:
            problems.append(f"does not say the {m} answer was missing")
    for pat in BANNED:
        hit = re.search(pat, low)
        if hit:
            problems.append(f'uses a diagnosis or advice word: "{hit.group(0)}"')
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]
    if len(sentences) > 4:
        problems.append(f"too long ({len(sentences)} sentences)")
    return problems


def template_summary(f: dict) -> str:
    parts = []
    for a in f["alerts"]:
        if a["type"] == "emergency":
            parts.append(f'the symptoms include "{a["matched_phrase"]}": "{a["symptom_text"]}"')
        elif a["type"] == "sleep":
            parts.append(f"sleep was {a['today']}, {a['change']} from the usual {a['usual_level']}, "
                         f"for {a['in_a_row']}")
        else:
            parts.append(f"{a['type']} was {a['today']}, {a['change']} from the usual {a['usual_level']}")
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


def summarize(f: dict, use_cache: bool = True) -> dict:
    """Returns {text, source: ai|ai_retry|template, checks: [...], attempts: [...]}."""
    key = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()[:16]
    cache = _cache_load() if use_cache else {}
    if key in cache:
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
    if out["source"] != "template" or not have_ai():
        cache[key] = out
        if use_cache:
            _cache_save(cache)
    return out
