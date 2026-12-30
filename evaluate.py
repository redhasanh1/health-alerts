"""Test set: checks the rules, the summary checker, and the AI summaries.

python evaluate.py          rules + checker tests, plus AI summaries if an API key is set
python evaluate.py --no-ai  skip the AI calls
Results go to data/eval_results.json and show on the "AI quality" page.
"""
from urllib.parse import unquote_plus
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from healthalerts import ai as ai_mod, app as web, monitor, rules, waiting  # noqa: E402
from healthalerts.ai import MODEL, broken_copies, check_summary, facts_for, have_ai, summarize, summarize_all, template_summary  # noqa: E402
from healthalerts.rules import CheckIn  # noqa: E402

# The tests always use the brief's sample only, even if "More made-up patients" is on in the app.
_MORE_TMP = tempfile.TemporaryDirectory()
rules.MORE_ON = Path(_MORE_TMP.name) / "more_on"
rules.ARRIVED = Path(_MORE_TMP.name) / "arrived.json"  # every sample check-in counts, unless a test says otherwise
# The brief's rule ("usual") for every test below; the last-2-days rule has its own tests (two_day_tests).
_real_load_config = rules.load_config
rules.load_config = lambda: {**_real_load_config(), "compare_to": "usual"}
_REAL_LOAD = rules.load_data   # main() points the default at no added check-ins
# "Being treated" emails to every nurse are kept here, never sent to the real test inbox.
OUTBOX = []
web.mailer.send = OUTBOX.append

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


def two_day_tests() -> list[dict]:
    """The last-2-days rule ("compare_to": "previous"): each check-in against the check-in before it."""
    cfg = {**_real_load_config(), "compare_to": "previous"}
    cases = []

    def check(name, got, exp):
        cases.append({"name": "2-day rule: " + name, "expected": exp, "got": got, "ok": got == exp})

    day = lambda d, mood, pain, sleep, sym="": CheckIn("PX", f"2026-12-0{d}", mood, pain, sleep, sym)
    cs = [day(1, 4, 2, 7), day(2, 4, 3, 7), day(3, 4, 6, 7), day(4, 4, 6, 7), day(5, 2, 6, 7), day(6, 2, 6, 4.5)]
    base, res = rules.evaluate_patient(cs, cfg)
    check("pain 2 -> 3 is a small jump (yellow), 3 -> 6 a big jump (red), 6 -> 6 no jump (green)",
          [rules.colour(r, base, cfg)[0] for r in res[1:4]], ["yellow", "red", "green"])
    check("mood down 2 is red; sleep down 2.5 h is red on one check-in (no 'in a row')",
          [[a.kind for a in r.alerts] for r in res[4:6]], [["mood"], ["sleep"]])
    out = rules.run_all(cfg)
    check("the sample's last 2 days: only Patient 10 is red (emergency words stay until a nurse sees them)",
          sorted(p["id"] for p in out["patients"] if p["alerts"]), ["P010"])
    people, sample, _ = rules.load_data(extra=rules.ROOT / "data" / "none.json", gate=False)
    b5, r5 = rules.evaluate_patient([c for c in sample if c.patient == "P005"][:4], cfg)
    check("Patient 5 on Dec 4: sleep 7.5 -> 4.5 h is a big jump, red when it arrives", [a.kind for a in r5[-1].alerts], ["sleep"])
    f = facts_for({"id": "P005", "baseline": b5, "about": ""}, r5[-1])
    t = template_summary(f)
    check("the summary says 'previous', not 'usual', and passes the checker",
          ["from the previous 7.5" in t, check_summary(t, f)], [True, []])
    keep = rules.more_on
    rules.more_on = lambda: True
    try:
        ps = rules.run_all(cfg)["patients"]
    finally:
        rules.more_on = keep
    col = {p["id"]: "red" if p["alerts"] else "yellow" if p["small"] else "green" for p in ps if p["id"] >= "P011"}
    check("the 10 made-up patients end the week 4 red, 3 yellow, 3 green",
          [sorted(k for k, v in col.items() if v == c) for c in ("red", "yellow", "green")],
          [["P011", "P012", "P013", "P014"], ["P015", "P016", "P017"], ["P018", "P019", "P020"]])
    return cases


def nurse_tests() -> list[dict]:
    """Who goes first, and which nurse gets the email. Uses its own state file, never the real one."""
    cfg = {**rules.DEFAULT_CONFIG}
    cases = []

    def check(name, got, exp):
        cases.append({"name": name, "expected": exp, "got": got, "ok": got == exp})

    def make(**people):
        out = []
        for pid, cs in people.items():
            for c in cs:
                c.patient = pid
            base, res = rules.evaluate_patient(cs, cfg)
            out.append({"id": pid, "baseline": base, "results": res, "alerts": [r for r in res if r.alerted]})
        return {"cfg": cfg, "patients": out}

    def order(out, waits):
        """waits: {patient: minutes}. Returns the line, first to last."""
        rows = [waiting.describe(p, [r.checkin.date for r in p["alerts"]], cfg, 1e6 - waits[p["id"]] * 60, 1e6)
                for p in out["patients"]]
        return [d["id"] for d in sorted(rows, key=lambda d: d["sort"])]

    base = lambda: [ci(1), ci(2), ci(3)]
    pain = lambda *v: base() + [ci(4 + i, pain=x) for i, x in enumerate(v)]
    words = lambda t: base() + [ci(4, sym=t)]
    two = lambda: base() + [ci(4, pain=7, mood=1)]

    check("Emergency goes before a patient who waited far longer", order(make(A=pain(9), B=words("fainted")), {"A": 500, "B": 0}), ["B", "A"])
    check("Two emergencies: longest wait first", order(make(A=words("fainted"), B=words("chest pain")), {"A": 1, "B": 5}), ["B", "A"])
    check("Two alerts at once go before one", order(make(A=pain(9), B=two()), {"A": 5, "B": 0}), ["B", "A"])
    check("Same step: longest wait first", order(make(A=pain(7), B=pain(7)), {"A": 5, "B": 20}), ["B", "A"])
    check("One alert at 59 minutes stays below two alerts", order(make(A=pain(9), B=two()), {"A": 59, "B": 0}), ["B", "A"])
    check("One alert at 60 minutes moves up a step", order(make(A=pain(7), B=two()), {"A": 60, "B": 0}), ["A", "B"])
    check("Getting worse goes before getting better", order(make(A=pain(9, 5), B=pain(7)), {"A": 20, "B": 0}), ["B", "A"])
    check("Waiting too long goes before getting worse", order(make(A=pain(9, 5), B=pain(7)), {"A": 130, "B": 70}), ["A", "B"])

    # Blind spots and quiet patients
    spots = lambda **k: [b["metric"] for b in rules.blind_spots({"pain": 3, "mood": 3, "sleep": 7, **k}, cfg)]
    check("Usual pain 7.3: the pain rule can never work", spots(pain=7.33), ["pain"])
    check("Usual pain exactly 7: the rule still works at 10", spots(pain=7), [])
    check("Usual mood 2: the mood rule can never work", spots(mood=2), ["mood"])
    quiet = lambda d: rules.quiet_days([ci(7)], d)
    check("Days since the last check-in, over a month end", [quiet("2026-12-07"), quiet("2026-12-09"), quiet("2027-01-01")], [0, 2, 25])
    out = make(A=pain(7), B=pain(9))
    out["patients"][0]["quiet"] = 2
    q = make(A=pain(7, 6), B=pain(9, 7))
    q["patients"][1]["quiet"] = 2
    check("An alert patient who went quiet goes first inside a step", order(q, {"A": 5, "B": 0}), ["B", "A"])
    check("Going quiet is shown as a reason", "Went quiet: no check-in for 2 days" in waiting.describe(out["patients"][0], ["2026-12-04"], cfg)["why"], True)

    # Check-ins with no alert that a nurse should still read
    def reads(*cs):
        res = rules.evaluate_patient([*base(), *cs], cfg)[1]
        return [(x["date"][-1], x["words"], x["skipped"]) for x in rules.to_read(res, cfg)], any(r.alerted for r in res)
    check("\"I'm dying\" with no pain answer: shown to a nurse, no alert", reads(ci(4, pain=None, sym="I think I\u2019m dying")), ([("4", ["dying"], ["pain"])], False))
    check("\"Heart attack\" stays on the list after a normal check-in", reads(ci(4, sym="Maybe a heart attack?"), ci(5)), ([("4", ["heart attack"], [])], False))
    check("\"Studying\" is not \"dying\"", reads(ci(4, sym="Studying all day")), ([], False))
    check("\"Cannot breath\", spelled wrong, is shown", reads(ci(4, sym="I cannot breath")), ([("4", ["can't breath"], [])], False))
    check("Skipped question: only the newest check-in counts", reads(ci(4, pain=None), ci(5)), ([], False))
    check("\"Chest pain\" with no pain answer is a real alert, not a note", reads(ci(4, pain=None, sym="chest pain")), ([], True))
    check("\"Im dying\" with very low mood: the mood alert fires and the words are shown too", reads(ci(4, mood=1, pain=0, sleep=24, sym="im dying ")), ([("4", ["dying"], [])], True))
    urgent = lambda c: [x["urgent"] for x in rules.to_read(rules.evaluate_patient([*base(), c], cfg)[1], cfg)]
    check("Skipped everything but wrote \"hes dead\": marked as a possible emergency", urgent(ci(4, None, None, None, "hes dead")), [True])
    check("Skipped everything but wrote words nobody listed: still a possible emergency", urgent(ci(4, None, None, None, "something is very wrong")), [True])
    check("Only skipped pain, normal message: ask them, not an emergency", urgent(ci(4, pain=None, sym="Slept ok")), [False])
    check("Nobody in the sample data needs this", [p["id"] for p in rules.run_all(cfg)["patients"] if p["read"]], [])

    # A template saved while there was no key must not be reused once there is one
    p = next(x for x in rules.run_all(cfg)["patients"] if x["id"] == "P007")
    f = facts_for(p, p["alerts"][0])
    keep = ai_mod.CACHE, ai_mod.have_ai, ai_mod._ask_claude
    with tempfile.TemporaryDirectory() as tmp:
        try:
            ai_mod.CACHE = Path(tmp) / "cache.json"
            ai_mod._ask_claude = lambda f, feedback=None: template_summary(f)
            ai_mod.have_ai = lambda: False
            first = summarize(f)["source"]
            ai_mod.have_ai = lambda: True
            check("Adding a key later: the AI writes the summary, not the old template", [first, summarize(f)["source"]], ["template", "ai"])
        finally:
            ai_mod.CACHE, ai_mod.have_ai, ai_mod._ask_claude = keep

    # The picture on each patient card: 50 is the alert line
    bars = {(p["id"], a.kind): web._bar(p, a, cfg, r.checkin.date) for p in rules.run_all(cfg)["patients"]
            for r in p["alerts"] for a in r.alerts if a.kind != "emergency"}
    check("Card picture: P007 pain is exactly on the line", (bars["P007", "pain"]["width"], bars["P007", "pain"]["past"]), (50, "exactly on the line"))
    check("Card picture: P003 pain is 1 past the line", bars["P003", "pain"]["past"], "1 past the line")
    check("Card picture: every alert reaches the line", all(b["width"] >= 50 for b in bars.values()), True)

    # More made-up patients: on adds 10, off is the brief's sample again, unchanged
    rules.set_more(True)
    more = rules.run_all(cfg)["patients"]
    alerts_by = {p["id"]: {r.checkin.date: sorted(a.kind for a in r.alerts) for r in p["alerts"]} for p in more}
    check("More patients on: 20 patients", len(more), 20)
    check("More patients on: the 10 sample patients get exactly the same alerts",
          all(alerts_by[k] == {d: sorted(v) for d, v in e.items()} for k, e in EXPECTED.items()), True)
    rules.set_more(False)
    check("More patients off: back to 10 patients and 8 emails", [len(rules.run_all(cfg)["patients"]),
          sum(len(p["alerts"]) for p in rules.run_all(cfg)["patients"])], [10, 8])

    # Friendly names: only the words people see change
    from healthalerts.names import friendly_page
    check("Friendly names: words change, links and form values keep the real code",
          friendly_page('<a href="/patient/P010" title="P010">P010</a><option value="N1">N1</option><code>P010</code>'),
          '<a href="/patient/P010" title="Patient 10">Patient 10</a><option value="N1">Nurse 1</option><code>P010</code>')
    p3 = next(p for p in rules.run_all(cfg)["patients"] if p["id"] == "P003")
    mail = web.build(p3, p3["alerts"][0], {"text": GOOD, "source": "template", "checks": []}, "N1")
    check("Friendly names: the email says Patient 3 and Nurse 1, and its link still works",
          [mail["Subject"].startswith("Patient 3: "), "for Nurse 1" in mail["Subject"], "/nurse/N1" in mail.get_body().get_content()], [True, True, True])

    # The project guide
    page = web.app.test_client().get("/guide").get_data(as_text=True)
    import re
    ids = set(re.findall(r'<section id="(\w+)"', page))
    check("Project guide: every link in the index leads to a section", set(re.findall(r'<a href="#(\w+)"', page)) == ids and len(ids) >= 6, True)

    real, real_monitor, real_sent = waiting.STATE, monitor.STATE, web.SENT
    with tempfile.TemporaryDirectory() as tmp:
        waiting.STATE = Path(tmp) / "nurses.json"
        monitor.STATE = Path(tmp) / "monitor.json"
        web.SENT = Path(tmp) / "sent.json"   # the tests never see or change the real sent log
        real_acks, web.ACKS = web.ACKS, Path(tmp) / "acks.json"
        try:
            t = 1e6
            check("Pretend monitor: a steady patient is never called worse in 2,000 readings",
                  sum(monitor.look(f"P{i:03}", t + k * 2)["direction"] != "steady" for i in range(1, 11) for k in range(200)), 0)
            monitor.set_mode("B", "away", t)
            check("Pretend monitor: notices the change within 30 seconds", monitor.look("B", t + 30)["direction"], "moving away from usual")
            check("Pretend monitor: still says so once the readings level off", monitor.look("B", t + 300)["direction"], "still away from usual")
            monitor.set_mode("B", "back", t + 300)
            check("Pretend monitor: notices moving back", monitor.look("B", t + 340)["direction"], "moving back to usual")
            monitor.clear()
            monitor.set_mode("B", "away", time.time() - 40)
            check("Pretend monitor moves a patient up inside a step", order(make(A=pain(9, 7), B=pain(9, 7)), {"A": 5, "B": 0}), ["B", "A"])
            check("Pretend monitor never beats emergency words", order(make(A=words("fainted"), B=two()), {"A": 0, "B": 5}), ["A", "B"])
            check("Pretend monitor never creates an alert", len(make(A=pain(7), B=base())["patients"][1]["alerts"]), 0)
            monitor.clear()
            waiting.clear()
            out = make(A=pain(9), B=pain(7), C=pain(7))
            out["patients"][2].update(alerts=[], read=[{"date": "2026-12-04", "urgent": True, "said": "im dead"}])
            st = lambda pid: {k: waiting.load(cfg)["cases"].get(pid, {}).get(k) for k in ("status", "nurse")}
            check("Accept works before any email is sent", [waiting.accept(out, "N1", "B"), st("B")], [True, {"status": "with", "nurse": "N1"}])
            check("The email then goes to the nurse who accepted", waiting.assign_alert(out, "B", "2026-12-04"), "N1")
            check("A busy nurse can't accept a second patient", waiting.accept(out, "N1", "A"), False)
            check("Two nurses can't accept the same patient", waiting.accept(out, "N2", "B"), False)
            waiting.assign_alert(out, "A", "2026-12-04")   # A is offered to N2
            check("A nurse can pick a \"please read\" patient instead", [waiting.accept(out, "N2", "C"), st("C")], [True, {"status": "with", "nurse": "N2"}])
            check("The patient that nurse was asked to see goes to the next free nurse", st("A"), {"status": "offered", "nurse": "N3"})
            waiting.clear()
            page = web.app.test_client()
            where = lambda r: r.headers.get("Location", "").split("?")[0]
            check("Who are you: nobody picked yet goes to the \"Who are you?\" page", where(page.get("/nurse/N1")), "/who")
            mail = web.app.test_client()   # a nurse clicks "I'm handling this" in an email, in a new browser
            mail.get("/nurse/N3")
            check("Email link: after Who are you?, the nurse goes on to the page the email linked to",
                  where(mail.post("/who", data={"who": "N3", "next": "/nurse/N3"})), "/nurse/N3")
            check("Email link: someone who picks another nurse doesn't land on that nurse's screen",
                  where(web.app.test_client().post("/who", data={"who": "N2", "next": "/nurse/N3"})), "/")
            page.post("/who", data={"who": "N2"})
            check("Who are you: N2 opening N1's old screen address goes to N2's own dashboard", where(page.get("/nurse/N1")), "/")
            check("Who are you: a nurse can't open the lead nurse's board (back to their dashboard)", where(page.get("/nurses")), "/")
            page.post("/patient/P010/accept", data={"nurse": "N1"})
            check("Who are you: N2 can't accept a patient for N1", st("P010"), {"status": None, "nurse": None})
            page.post("/who", data={"who": "lead"})   # the lead nurse can act for anyone
            page.post("/patient/P010/accept", data={"nurse": "N1"})
            page.post("/who", data={"who": "N2"})
            page.post("/nurse/N1/done")
            check("Who are you: N2 can't press N1's Done", st("P010"), {"status": "with", "nurse": "N1"})
            page.post("/who", data={"who": "N1"})
            page.post("/nurse/N1/pass")
            check("\"Give to someone else\" does not finish a patient the nurse is with", st("P010"), {"status": "with", "nurse": "N1"})
            check("The old switch address is gone", page.post("/nurse/N1/status", data={"free": "1"}).status_code, 404)
            page.post("/nurse/N1/done")
            check("Only the Done button finishes the patient, and the nurse is free again",
                  [st("P010")["status"], waiting.load(cfg)["nurses"]["N1"]["free"]], ["done", True])
            check("Who are you: a nurse can't assign for another nurse from the board (back to their dashboard)",
                  [where(page.post("/patient/P003/accept", data={"nurse": "N2", "next": "/nurses"})), st("P003")["status"]], ["/", None])
            page.post("/who", data={"who": "lead"})
            check("Assign on the nurse board goes back to the board",
                  page.post("/patient/P003/accept", data={"nurse": "N2", "next": "/nurses"}).headers["Location"].split("?")[0].endswith("/nurses"), True)
            waiting.clear()
            # Two nurses on two computers: each has their own browser (own cookie).
            n1, n3 = web.app.test_client(), web.app.test_client()
            fresh = web.app.test_client()
            check("Nobody picked yet: the nurse site shows 'Who are you?' first, then the page they asked for; the guide stays open",
                  [fresh.get("/").headers.get("Location"), fresh.get("/patient/P003").headers.get("Location"),
                   fresh.post("/who", data={"who": "N2", "next": "/patient/P003"}).headers.get("Location"),
                   web.app.test_client().get("/guide").status_code],
                  ["/who", "/who?next=/patient/P003", "/patient/P003", 200])
            check("Who are you: picking a nurse goes straight to the dashboard",
                  n1.post("/who", data={"who": "N1"}).headers["Location"].split("?")[0], "/")
            n3.post("/who", data={"who": "N3"})
            screen = n1.get("/").get_data(as_text=True)
            team_box = screen.split('class="panel team')[1].split("</div>")[0]
            check("Dashboard for a nurse: the top box shows only that nurse, not the other two",
                  ["Nurse 1" in team_box, "Nurse 2" in team_box, "Nurse 3" in team_box], [True, False, False])
            check("Dashboard for a nurse: no button to send emails (nurses receive alerts, they don't send them)",
                  'action="/send"' in screen, False)
            check("Two addresses: the nurse site sends Patient side links to its own address (port 5051)",
                  n1.get("/add").headers["Location"], "http://localhost:5051/")
            patient_site = web.app.test_client()
            side = patient_site.get("/", base_url="http://localhost:5051").get_data(as_text=True)
            check("Two addresses: the patient side has only patient pages (the dashboard sends you back to check-in)",
                  [patient_site.get("/nurses", base_url="http://localhost:5051").headers.get("Location"), "Patient check-in" in side,
                   "Who needs help" in side], ["/", True, False])
            check("Patient side: shows the brief's alert rules (usual level, pain +3, mood -2, sleep -2.5 twice, emergency words)",
                  all(x in side for x in ("When is it an alert?", "3 or more points <b>above</b>", "2 or more points <b>below</b>",
                                          "2.5 or more hours", "&ldquo;chest pain&rdquo;")), True)
            check("Patient side: one card per patient (10), each with one colour: 6 red, 1 yellow, 3 green",
                  [side.count('class="pcard c-'), side.count('class="pcard c-red'), side.count('class="pcard c-yellow'), side.count('class="pcard c-green')], [10, 6, 1, 3])
            check("Patient side: each card shows the week average next to the usual level", "Week average of 7 check-ins" in side, True)
            # Start empty, then patients send their weeks.
            emailed = []
            real_email = web._email
            web._email = lambda out, only=None: (emailed.append(only), (0, []))[1]
            rules.set_arrived([])
            try:
                ps = patient_site
                empty = ps.get("/", base_url="http://localhost:5051").get_data(as_text=True)
                check("After Reset nothing has arrived, so the nurse dashboard needs no nurse",
                      ["0 of 7 sent" in empty, "0 of 10 patients need a nurse" in n1.get("/").get_data(as_text=True)], [True, True])
                r = ps.post("/arrive", data={"patient": "P001"}, base_url="http://localhost:5051")
                home = n1.get("/").get_data(as_text=True)
                check("Green: a clean week is not emailed and shows on the dashboard as one green card to acknowledge",
                      ["Green: clean" in unquote_plus(r.headers["Location"]), list(emailed), 'href="/patient/P001"' in home.split('id="green"')[1]], [True, [], True])
                r = ps.post("/arrive", data={"patient": "P004"}, base_url="http://localhost:5051")
                check("Yellow: Patient 4 (pain 5, usual 3: two thirds of the way to the alert line) is yellow, not emailed",
                      ["Yellow" in unquote_plus(r.headers["Location"]), list(emailed)], [True, []])
                ps.post("/arrive", data={"patient": "P003"}, base_url="http://localhost:5051")
                check("Red: Patient 3's two pain alerts (6, usual 2) are emailed", list(emailed), ["P003|2026-12-05", "P003|2026-12-06"])
                home = n1.get("/").get_data(as_text=True)
                secs = {k: home.split(f'id="{k}"')[1].split("</section>")[0] for k in ("red", "yellow", "green")}
                check("One card per patient: Patient 3 (red and yellow check-ins) is only under Red",
                      ['href="/patient/P003"' in secs["red"], 'href="/patient/P003"' in secs["yellow"]], [True, False])
                r = n1.post("/patient/P004/accept", data={"nurse": "N1", "next": "/"})
                check("Red first: a nurse can't take a yellow patient while a red patient has no nurse",
                      ["Red+first" in r.headers["Location"], st("P004")], [True, {"status": None, "nurse": None}])
                OUTBOX.clear()
                r = n1.post("/patient/P003/accept", data={"nurse": "N1", "next": "/"})
                n3.post("/patient/P004/accept", data={"nurse": "N3", "next": "/"})
                check("Red patient taken: one email to every nurse and the lead nurse saying who is treating them; a yellow take sends none",
                      [len(OUTBOX), OUTBOX[0]["Subject"] if OUTBOX else None, OUTBOX[0]["To"] if OUTBOX else None,
                       "Every+nurse+was+emailed" in r.headers["Location"], web.DISCLAIMER in OUTBOX[0].get_body(("plain",)).get_content() if OUTBOX else None],
                      [1, "Patient 3 is being treated by Nurse 1 (red alert)", "n1@test.local, n2@test.local, n3@test.local, lead@test.local", True, True])
                check("Red first: once every red patient has a nurse, another nurse takes the yellow one",
                      [st("P003"), st("P004")], [{"status": "with", "nurse": "N1"}, {"status": "with", "nurse": "N3"}])
                n3.post("/patient/P003/accept", data={"nurse": "N3", "next": "/"})
                check("Still one nurse per patient and one patient per nurse", st("P003"), {"status": "with", "nurse": "N1"})
                ack2 = web.app.test_client(); ack2.post("/who", data={"who": "N2"})
                ack2.post("/ack", data={"key": [f"P001|2026-12-0{d}" for d in range(1, 8)]})
                home = n1.get("/").get_data(as_text=True)
                check("Green: Acknowledge records who saw it, takes no nurse, and the patient moves to Done today",
                      [web._acks().get("P001|2026-12-01", {}).get("by"), st("P001"), "Acknowledged by Nurse 2" in home],
                      ["N2", {"status": None, "nurse": None}, True])
                waiting.clear()
                # Add one check-in yourself, for a patient whose week was not sent yet (kept in a temp file).
                extra = Path(_MORE_TMP.name) / "extra.json"
                keep_add, keep_load = rules.add_checkin, rules.load_data
                rules.add_checkin = lambda e, *a: keep_add(e, extra)
                rules.load_data = lambda *a, **k: _REAL_LOAD(*a, **{**k, "extra": extra})
                try:
                    emailed.clear()
                    r = ps.post("/add", data={"patient": "P005", "date": "2026-12-08", "mood": "3", "pain": "9", "sleep": "7", "symptoms": ""},
                                base_url="http://localhost:5051")
                    msg = unquote_plus(r.headers.get("Location", ""))
                    check("Add one yourself: the patient's earlier days arrive first, so the new one is compared and its alert emailed",
                          ["earlier check-ins (7) were sent first" in msg, "+P005|2026-12-08" in rules.arrived(), "P005|2026-12-08" in emailed],
                          [True, True, True])
                    dup = ps.post("/add", data={"patient": "P006", "date": "2026-12-03", "mood": "3", "pain": "7", "sleep": "6"},
                                  base_url="http://localhost:5051")
                    check("Add one yourself: a day already in the file is refused even before that week was sent",
                          [dup.status_code, "already has a check-in on 2026-12-03" in dup.get_data(as_text=True)], [400, True])
                    form = ps.get("/", base_url="http://localhost:5051").get_data(as_text=True)
                    check("Add one yourself: the form suggests the day after each patient's newest check-in",
                          ['"P005": "2026-12-09"' in form, '"P006": "2026-12-08"' in form], [True, True])
                finally:
                    rules.add_checkin, rules.load_data = keep_add, keep_load
                ps.post("/arrive", data={"patient": "all"}, base_url="http://localhost:5051")
                check("Send all 10 weeks: every sample check-in arrives", len([k for k in rules.arrived() if not k.startswith("+")]), 69)
            finally:
                web._email = real_email
                rules.set_arrived(None)
            check("Dashboard for a nurse: the You box names the next patient (the emergency first) with Take",
                  ["Your next patient" in team_box, "Take Patient 10" in team_box], [True, True])
            check("Dashboard for a nurse: every patient who needs a nurse has a Take button",
                  all(f"Take Patient {x}" in screen for x in (3, 5, 7, 8, 9, 10)), True)
            n1.post("/patient/P007/accept", data={"nurse": "N1", "next": "/"})
            r = n3.post("/patient/P007/accept", data={"nurse": "N3", "next": "/"})
            check("Two nurses, same patient: the second one is told it's too late", "Too+late" in r.headers["Location"] and "N1" in r.headers["Location"], True)
            check("Two nurses, same patient: the first nurse keeps the patient", st("P007"), {"status": "with", "nurse": "N1"})
            check("The other nurse's dashboard now shows who has the patient",
                  'Nurse 1 is helping' in n3.get("/").get_data(as_text=True), True)
            check("The nurse who took the patient sees \"You're with\" and a Done button on the dashboard",
                  all(x in n1.get("/").get_data(as_text=True) for x in ("You're with", "Done with Patient 7")), True)
            waiting.clear()
            import threading
            n2 = web.app.test_client(); n2.post("/who", data={"who": "N2"})
            go = threading.Barrier(3)
            def race(cl, n):
                go.wait()
                cl.post("/patient/P008/accept", data={"nurse": n, "next": "/"})
            ts = [threading.Thread(target=race, args=a) for a in ((n1, "N1"), (n2, "N2"), (n3, "N3"))]
            [t.start() for t in ts]; [t.join() for t in ts]
            s_ = waiting.load(cfg)
            check("Three nurses press Take on the same patient at the same moment: exactly one gets them",
                  [st("P008")["status"], sum(not v["free"] for v in s_["nurses"].values())], ["with", 1])
            waiting.clear()
            # Done before the email went out (the bug in the screenshot: Patient 10 stayed under Emergency).
            n1.post("/patient/P010/accept", data={"nurse": "N1", "next": "/"}); n1.post("/nurse/N1/done", data={"next": "/"})
            home = n1.get("/").get_data(as_text=True)
            check("Done before the email: the patient leaves Red (not back under Emergency)",
                  [home.count("Take Patient 10"), 'href="/patient/P010"' in home.split('id="red"')[1].split("</section>")[0]], [0, False])
            out_ = rules.run_all()
            check("Done before the email: sending the email later does not reopen the patient",
                  [waiting.assign_alert(out_, "P010", "2026-12-02"), st("P010")["status"]], ["N1", "done"])
            waiting.clear()
            lead = web.app.test_client(); lead.post("/who", data={"who": "lead"})
            for n, pid in (("N1", "P003"), ("N2", "P005"), ("N3", "P010")):
                lead.post(f"/patient/{pid}/accept", data={"nurse": n})
            n3page = n3.get("/patient/P007").get_data(as_text=True)
            check("All nurses busy: the patient page says so, and lists who each nurse is with",
                  all(x in n3page for x in ("All 3 nurses are busy", "Nurse 1: busy with Patient 3", "Nurse 2: busy with Patient 5", "Nurse 3: busy with Patient 10")), True)
            waiting.clear()
            out = make(A=pain(7), B=pain(7, 7), C=pain(7), D=pain(7), E=words("fainted"), F=words("chest pain"))
            for x in "ABC":
                waiting.assign_alert(out, x, "2026-12-04")
            check("Emergency, every nurse only asked to see someone: it still goes to a nurse, not the lead",
                  waiting.assign_alert(out, "E", "2026-12-04") in ("N1", "N2", "N3"), True)
            bumped = [x for x in "ABC" if waiting.load(cfg)["cases"][x]["status"] == "waiting"]
            check("That nurse's routine patient goes back in line (nobody is lost)", len(bumped), 1)
            waiting.take(out, waiting.load(cfg)["cases"]["E"]["nurse"], "E")
            for n in ("N1", "N2", "N3"):
                pid_ = waiting.nurse_case(waiting.load(cfg), n)[0]
                if pid_ and waiting.load(cfg)["cases"][pid_]["status"] == "offered":
                    waiting.take(out, n, pid_)
            check("A nurse who is with a patient is never taken away, even for an emergency",
                  waiting.assign_alert(out, "F", "2026-12-04"), "lead")
            waiting.clear()
            out = make(A=pain(7), B=pain(7, 7), C=pain(7), D=pain(7), E=words("fainted"))
            st = lambda: waiting.load(cfg)
            who = lambda n: waiting.nurse_case(st(), n)[0]
            to = [waiting.assign_alert(out, p, "2026-12-04") for p in "ABCD"]
            check("Each alert goes to one free nurse, then to the lead nurse", to, ["N1", "N2", "N3", "lead"])
            check("A second alert goes to the nurse who has the patient", waiting.assign_alert(out, "B", "2026-12-05"), "N2")
            check("Another nurse can't take the patient", waiting.take(out, "N1", "B"), False)
            waiting.take(out, "N1", "A")
            check("Taking a patient makes the nurse busy", waiting.busy(st(), "N1"), True)
            check("An emergency with no nurse completely free goes to the nurse asked to see the least urgent patient (N3, C goes back in line)",
                  [waiting.assign_alert(out, "E", "2026-12-04"), st()["cases"]["C"]["status"]], ["N3", "waiting"])
            waiting.done(out, "N1")
            check("Done makes the nurse free and brings the most urgent waiting patient (C waited longest)", [waiting.busy(st(), "N1"), who("N1")], [False, "C"])
            waiting.pass_on(out, "N3")
            check("\"Give to someone else\": the patient waits, never goes back to the same nurse",
                  [[d["id"] for d in waiting.in_line(st(), out)], st()["cases"]["E"]["passed"]], [["E"], ["N3"]])
            check("\"Give to someone else\": that nurse stays free and gets the next patient", who("N3"), "D")
            waiting.take(out, "N2", "B")
            waiting.done(out, "N2")
            check("The passed patient goes to the next free nurse", who("N2"), "E")
            check("Nobody is lost: every patient is done, with a nurse or in line",
                  sorted([p for p, c in st()["cases"].items() if c["status"] == "done"] + [who(n) for n in ("N1", "N2", "N3")]
                         + [d["id"] for d in waiting.in_line(st(), out)]), ["A", "B", "C", "D", "E"])
            waiting.clear()
            out = make(A=pain(7), B=pain(7), C=pain(7), D=pain(7))
            for p in "ABCD":
                waiting.assign_alert(out, p, "2026-12-04")   # N1-N3 asked to see A-C, D waits
            waiting.take(out, "N1", "A")
            check("Assign: the lead nurse gives a waiting patient to a free nurse", [waiting.accept(out, "N2", "D"), who("N2")], [True, "D"])
            check("Assign: the patient that nurse was asked to see goes back in line", [d["id"] for d in waiting.in_line(st(), out)], ["B"])
            check("Assign: a busy nurse can't be given a second patient", waiting.accept(out, "N1", "B"), False)
            st_old = st()
            st_old["nurses"]["N3"]["free"] = False   # saved by the old Available/Occupied switch
            waiting.save(st_old)
            check("No switch: a nurse saved as Occupied with no patient is free again", waiting.busy(st(), "N3"), False)
        finally:
            waiting.STATE, monitor.STATE, web.SENT = real, real_monitor, real_sent
            web.ACKS = real_acks
    return cases


def main():
    load = rules.load_data
    rules.load_data = lambda **k: load(**{**k, "extra": rules.ROOT / "data" / "none.json"})  # not check-ins added in a demo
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

    ncases = nurse_tests() + two_day_tests()

    path = rules.ROOT / "data" / "eval_results.json"
    ai = {"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": MODEL if have_ai() else "off (no API key)", "cases": [], "total": 0, "first_try": 0, "final_ok": 0, "template": 0}
    if have_ai() and "--no-ai" not in sys.argv:
        jobs = [(p, r) for p in out["patients"] for r in p["alerts"]]
        for (p, r), s in zip(jobs, summarize_all([facts_for(p, r) for p, r in jobs], use_cache=False)):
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

    # Attack the checker: break every true summary in many ways. Each one must be blocked.
    saved = {c["key"]: c["text"] for c in ai["cases"]}
    kinds_seen, missed, sources = {}, [], 0
    for p in out["patients"]:
        for r in p["alerts"]:
            f = facts_for(p, r)
            for text in {saved.get(f"{p['id']} {r.checkin.date}"), template_summary(f)} - {None}:
                if check_summary(text, f):
                    continue
                sources += 1
                for kind, bad in broken_copies(text, f):
                    k = kinds_seen.setdefault(kind, {"name": kind, "total": 0, "caught": 0})
                    k["total"] += 1
                    if check_summary(bad, f):
                        k["caught"] += 1
                    else:
                        missed.append(f"{kind}: {bad}")
    attack = {"total": sum(k["total"] for k in kinds_seen.values()), "caught": sum(k["caught"] for k in kinds_seen.values()),
              "sources": sources, "missed": missed, "kinds": sorted(kinds_seen.values(), key=lambda k: -k["total"])}

    res = {"at": datetime.now().strftime("%Y-%m-%d %H:%M"),
           "rules": {"total": len(cases), "passed": sum(c["ok"] for c in cases), "cases": cases},
           "checker": {"total": len(ccases), "passed": sum(c["ok"] for c in ccases), "cases": ccases},
           "nurses": {"total": len(ncases), "passed": sum(c["ok"] for c in ncases), "cases": ncases},
           "attack": attack,
           "ai": ai}
    path.write_text(json.dumps(res, indent=2, default=str))
    print(f"Rules: {res['rules']['passed']}/{res['rules']['total']}  "
          f"Checker: {res['checker']['passed']}/{res['checker']['total']}  "
          f"Nurses: {res['nurses']['passed']}/{res['nurses']['total']}  "
          f"Attack: caught {attack['caught']}/{attack['total']}  "
          f"AI first try: {ai['first_try']}/{ai['total']}, after retry: {ai['final_ok']}/{ai['total']}")
    for m in missed:
        print("GOT PAST THE CHECKER:", m)
    for c in cases + ccases + ncases:
        if not c["ok"]:
            print("FAILED:", c["name"], c.get("got"), c.get("problems"))


if __name__ == "__main__":
    main()
