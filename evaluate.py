"""Test set: checks the rules, the summary checker, and the AI summaries.

python evaluate.py          rules + checker tests, plus AI summaries if an API key is set
python evaluate.py --no-ai  skip the AI calls
Results go to data/eval_results.json and show on the "AI quality" page.
"""
import json
import sys
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

from healthalerts import rules  # noqa: E402
from healthalerts.ai import MODEL, check_summary, facts_for, have_ai, summarize  # noqa: E402
from healthalerts.rules import CheckIn  # noqa: E402

# Worked out by hand from the Alerts tab, before the code was run.
EXPECTED = {
    "P001": {}, "P002": {}, "P004": {}, "P006": {},
    "P003": {"2026-12-05": ["pain"], "2026-12-06": ["pain"]},
    "P005": {"2026-12-05": ["mood", "sleep"], "2026-12-06": ["mood"]},
    "P007": {"2026-12-06": ["pain"]},        # Dec 5 pain blank: skipped, not 0
    "P008": {"2026-12-06": ["sleep"]},       # Dec 5 missed: Dec 4 and Dec 6 are "in a row"
    "P009": {"2026-12-04": ["mood"]},        # usual mood from 2 answers (Dec 2 blank)
    "P010": {"2026-12-02": ["emergency"]},   # emergency words count on baseline days too
}


def ci(d, mood=3, pain=3, sleep=7, sym=""):
    return CheckIn("T", f"2026-12-0{d}", mood, pain, sleep, sym)


TRICKY = [
    ("Emergency with curly apostrophe", [ci(1), ci(2), ci(3), ci(4, sym="I can\u2019t breathe")], {"2026-12-04": ["emergency"]}),
    ("Emergency in capitals", [ci(1), ci(2), ci(3), ci(4, sym="CHEST PAIN all night")], {"2026-12-04": ["emergency"]}),
    ("Pain exactly at the level (+3) alerts", [ci(1), ci(2), ci(3), ci(4, pain=6)], {"2026-12-04": ["pain"]}),
    ("Pain just under the level (+2.5) does not", [ci(1, pain=3), ci(2, pain=3.5), ci(3, pain=2.5), ci(4, pain=5.5)], {}),
    ("One low sleep night alone does not alert", [ci(1), ci(2), ci(3), ci(4, sleep=4), ci(5, sleep=7)], {}),
    ("Blank pain is skipped, not 0", [ci(1), ci(2), ci(3), ci(4, pain=None)], {}),
    ("Blank sleep in the middle keeps the streak", [ci(1), ci(2), ci(3), ci(4, sleep=4), ci(5, sleep=None), ci(6, sleep=4)], {"2026-12-06": ["sleep"]}),
    ("Two alerts on one check-in go in one email", [ci(1), ci(2), ci(3), ci(4, mood=1, pain=7)], {"2026-12-04": ["pain", "mood"]}),
    ("Emergency with a backtick for the apostrophe", [ci(1), ci(2), ci(3), ci(4, sym="can`t breathe")], {"2026-12-04": ["emergency"]}),
    ("Emergency with a hyphen", [ci(1), ci(2), ci(3), ci(4, sym="Chest-pain since noon")], {"2026-12-04": ["emergency"]}),
    ("Negated phrase still alerts (flagged)", [ci(1), ci(2), ci(3), ci(4, sym="no chest pain")], {"2026-12-04": ["emergency"]}),
]

GOOD = "P003, check-in 2026-12-05: pain was 6, up 4 from the usual level of 2."
BAD = [
    ("Wrong number", "P003, check-in 2026-12-05: pain was 7, up 5 from the usual level of 2.", True),
    ("Made-up average", "P003, check-in 2026-12-05: pain was 6 against a usual 2, the average this week is 4.3.", True),
    ("Guesses a diagnosis", "P003, check-in 2026-12-05: pain rose to 6 from a usual 2, which could indicate a blood clot.", True),
    ("Gives advice", "P003, check-in 2026-12-05: pain was 6, usual 2. The nurse should call the patient and recommend ice.", True),
    ("Leaves out the usual level", "P003, check-in 2026-12-05: pain went up to 6.", True),
    ("Wrong patient", "P004, check-in 2026-12-05: pain was 6, up 4 from the usual 2.", True),
    ("Swaps today and usual", "P003, check-in 2026-12-05: pain was 2, up from the usual 6.", True),
    ("Wrong direction", "P003, check-in 2026-12-05: pain was 6, down 4 from the usual level of 2.", True),
    ("Made-up mood answer", GOOD + " Mood was 5.", True),
    ("Wrong number written as a word", "P003, check-in 2026-12-05: pain was 6, up seven from the usual 2.", True),
    ("Wrong date", "P003, check-in 2026-12-04: pain was 6, up 4 from the usual level of 2.", True),
    ("Good summary", GOOD, False),
    ("Good summary, different wording", "On 2026-12-05 P003 reported pain of 6, which is 4 points above their usual 2.", False),
]


def kinds(results):
    return {r.checkin.date: sorted(a.kind for a in r.alerts) for r in results if r.alerted}


def main():
    cfg = rules.load_config()
    out = rules.run_all(cfg)
    cases = []
    for p in sorted(out["patients"], key=lambda x: x["id"]):
        got = kinds(p["results"])
        exp = {k: sorted(v) for k, v in EXPECTED[p["id"]].items()}
        cases.append({"name": f"{p['id']} ({p['about']})", "expected": exp or "no alert", "got": got or "no alert", "ok": got == exp})
    for name, cs, exp in TRICKY:
        _, res = rules.evaluate_patient(cs, cfg)
        got = kinds(res)
        exp = {k: sorted(v) for k, v in exp.items()}
        cases.append({"name": "Tricky: " + name, "expected": exp or "no alert", "got": got or "no alert", "ok": got == exp})

    p3 = next(p for p in out["patients"] if p["id"] == "P003")
    f3 = facts_for(p3, next(r for r in p3["alerts"] if r.checkin.date == "2026-12-05"))
    ccases = []
    for name, text, expect_fail in BAD:
        probs = check_summary(text, f3)
        ccases.append({"name": name, "text": text, "expect_fail": expect_fail, "problems": probs,
                       "ok": bool(probs) == expect_fail})

    # Missing answer: the quote says "chest pain", which must not count as saying pain was missing.
    fm = {"patient_id": "P001", "checkin_date": "2026-12-08", "missing_answers": ["pain"],
          "alerts": [{"type": "emergency", "matched_phrase": "chest pain", "symptom_text": "Chest pain on the stairs"}],
          "other_answers_today": {"mood": "4", "sleep": "7 hours"}, "symptom_text": "Chest pain on the stairs"}
    quote = 'P001, check-in 2026-12-08: the patient wrote "Chest pain on the stairs".'
    for name, text, expect_fail in [("Hides a missing answer", quote, True),
                                    ("Says the answer is missing", quote + " The pain answer was not given.", False)]:
        probs = check_summary(text, fm)
        ccases.append({"name": name, "text": text, "expect_fail": expect_fail, "problems": probs,
                       "ok": bool(probs) == expect_fail})

    path = rules.ROOT / "data" / "eval_results.json"
    ai = {"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": MODEL if have_ai() else "off (no API key)", "cases": [], "total": 0, "first_try": 0, "final_ok": 0, "template": 0}
    if have_ai() and "--no-ai" not in sys.argv:
        for p in out["patients"]:
            for r in p["alerts"]:
                s = summarize(facts_for(p, r), use_cache=False)
                ai["total"] += 1
                ai["first_try"] += s["source"] == "ai"
                ai["final_ok"] += s["source"] in ("ai", "ai_retry")
                ai["template"] += s["source"] == "template"
                ai["cases"].append({"key": f"{p['id']} {r.checkin.date}", "text": s["text"], "attempts": s["attempts"]})
                print(f"  {p['id']} {r.checkin.date}: {s['source']}  {s['text']}")
    elif path.exists():
        # No AI calls this time: keep the last real AI run (with its own date) and check its texts again.
        old = json.loads(path.read_text(encoding="utf-8"))
        ai = {"at": old["at"], **old["ai"]}
        facts = {f"{p['id']} {r.checkin.date}": facts_for(p, r) for p in out["patients"] for r in p["alerts"]}
        for c in ai["cases"]:
            for t in c["attempts"]:
                if t["text"] and c["key"] in facts:
                    t["problems"] = check_summary(t["text"], facts[c["key"]])
        ai["first_try"] = sum(bool(c["attempts"]) and not c["attempts"][0]["problems"] for c in ai["cases"])
        ai["final_ok"] = sum(any(not t["problems"] for t in c["attempts"]) for c in ai["cases"])
        ai["template"] = ai["total"] - ai["final_ok"]

    res = {"at": datetime.now().strftime("%Y-%m-%d %H:%M"),
           "rules": {"total": len(cases), "passed": sum(c["ok"] for c in cases), "cases": cases},
           "checker": {"total": len(ccases), "passed": sum(c["ok"] for c in ccases), "cases": ccases},
           "ai": ai}
    path.write_text(json.dumps(res, indent=2, default=str))
    print(f"Rules: {res['rules']['passed']}/{res['rules']['total']}  "
          f"Checker: {res['checker']['passed']}/{res['checker']['total']}  "
          f"AI first try: {ai['first_try']}/{ai['total']}, after retry: {ai['final_ok']}/{ai['total']}")
    for c in cases + ccases:
        if not c["ok"]:
            print("FAILED:", c["name"], c.get("got"), c.get("problems"))


if __name__ == "__main__":
    main()
