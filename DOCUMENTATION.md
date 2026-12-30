# Health Alerts: full documentation and learning guide

> **Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.**

This file explains **everything** about the project: what it does, why it is built this way, how every calculation works, how the parts fit together, and a log of every change we make. It is written so you can learn from it. Read it top to bottom once, then use the contents to jump around.

**Rule for this repo:** every prompt that changes something adds an entry to the [Change log](#13-change-log), and any section that is no longer true gets updated.

## Contents
1. [The problem in plain words](#1-the-problem-in-plain-words)
2. [Key ideas you need first](#2-key-ideas-you-need-first)
3. [System design: the big picture](#3-system-design-the-big-picture)
4. [Project organization: every file and folder](#4-project-organization-every-file-and-folder)
5. [Data: what goes in](#5-data-what-goes-in)
6. [The rules engine: the logic behind every calculation](#6-the-rules-engine-the-logic-behind-every-calculation)
7. [Worked examples: all ten patients by hand](#7-worked-examples-all-ten-patients-by-hand)
8. [The AI layer: how summaries are written and checked](#8-the-ai-layer-how-summaries-are-written-and-checked)
9. [Emails: the test inbox](#9-emails-the-test-inbox)
10. [The web app: pages, routes and request flow](#10-the-web-app-pages-routes-and-request-flow)
11. [Testing and evaluation](#11-testing-and-evaluation)
12. [Running it, settings, and troubleshooting](#12-running-it-settings-and-troubleshooting)
13. [Change log](#13-change-log)
14. [Glossary](#14-glossary)
15. [Lessons learned](#15-lessons-learned)

---

## 1. The problem in plain words

Mindstride patients send a short check-in every day: **mood** (1 to 5, 5 is best), **pain** (0 to 10, 10 is worst), **hours of sleep**, and **symptoms** in their own words. A care team can't read hundreds of these, so they can miss a patient who is getting worse.

The tool:
1. reads the check-ins,
2. works out each patient's **usual level**,
3. applies **fixed rules** to decide who needs an alert,
4. asks **AI (Claude)** to write a short summary of what changed,
5. **checks the AI's summary with code** so it can't invent numbers or give medical advice,
6. emails the alert to a **test inbox** (Mailpit), never a real person.

**The most important design idea:** *rules decide, AI describes, code checks.* The AI never decides who gets an alert, because AI can be wrong in ways that are hard to predict. Rules are predictable and testable. The AI only turns facts into readable sentences, and code checks those sentences before they go out.

The brief is in `brief/project5_brief.pdf`. The rules come from the first tab and the Alerts tab of `data/sample_data.xlsx`.

---

## 2. Key ideas you need first

| Idea | Meaning in this project |
|---|---|
| **Check-in** | One row of data: patient, date, mood, pain, sleep, symptoms |
| **Usual level (baseline)** | The average of a patient's **first 3 check-ins**, per measure. Everything after is compared with it |
| **Change** | Today's value minus the usual level. Pain going **up** is bad; mood and sleep going **down** is bad |
| **Alert level (threshold)** | How big a change must be to alert: pain +3, mood −2, sleep −2.5 h |
| **Blank answer** | A missing value. It is **left out**, never treated as 0 (a 0 would look like "no pain" or "no sleep") |
| **Missed check-in** | A day with no row at all. It is **skipped** |
| **"Two in a row"** | For sleep: the last two check-ins the patient actually did, not two calendar days |
| **Emergency words** | "chest pain", "can't breathe", "fainted". If any of them appears in the symptoms, it alerts on **any** day |
| **Facts** | The exact numbers and words the code hands to the AI. The AI may only use these |
| **Checker** | Code (`check_summary`) that reads the AI text and lists problems |
| **Template summary** | A plain sentence built by code, used if the AI is off or fails twice |

---

## 3. System design: the big picture

### 3.1 Data flow (one pass from file to inbox)

```
 ┌──────────────────────────┐
 │ data/sample_data.xlsx    │   10 made-up patients, 69 check-ins
 │ data/extra_checkins.json │   check-ins you add in the app
 └────────────┬─────────────┘
              ▼
 rules.load_data()        reads Excel with openpyxl, turns blanks into None,
              │           lists every blank answer as a "problem"
              ▼
 rules.run_all(cfg)       groups check-ins by patient, then for each patient:
              │             baseline()          → usual level
              │             evaluate_patient()  → alerts per check-in
              │             watchlist()         → slow changes (not emailed)
              │             urgency()           → sort order
              ▼
 ai.facts_for()           builds the ONLY facts the AI may use
              ▼
 ai.summarize()           Claude writes → check_summary() → pass? done
              │                         → fail? retry once with the problems listed
              │                         → fail again / no key? template_summary()
              ▼
 mailer.build() / send()  email: disclaimer, summary, check result, rule results
              ▼
 Mailpit (localhost:1025 SMTP, view at localhost:8025)
```

### 3.2 Layers and why they are separate

| Layer | File | Knows about | Does NOT know about |
|---|---|---|---|
| Data and rules | `rules.py` | Excel, config, maths | AI, email, web |
| AI | `ai.py` | Facts, Claude, checking | Web, email sending |
| Email | `mailer.py` | Building and sending an email | Rules maths |
| Web | `app.py` + `templates/` | Pages, buttons, charts | How rules work inside |

**Why?** Each layer can be tested on its own (`evaluate.py` tests rules and the checker without starting the website). You can change how the page looks without risking the alert logic. This is called **separation of concerns**.

### 3.3 Design decisions (and why)

| Decision | Why |
|---|---|
| Rules in code, not AI | Predictable, testable, and the brief requires "our rules decide" |
| Alert levels in `config.json` | Change a level without touching code (the finalist call asks for exactly this) |
| Everything recalculated on each page load | Only 69 rows, so it's instant, and there's no stale data or database to manage |
| No database; JSON files for added check-ins and the sent log | Simplest thing that works; the brief says skip "running non-stop" |
| AI summary checked by code before sending | AI can make up numbers; the score for "Quality of AI use" rewards checking |
| One retry with feedback, then a template | Gives the AI a fair second chance; the nurse always gets *something* correct |
| Summary cache keyed by a hash of the facts | Same facts → same summary, so it's cheaper and stable for the video |
| Flask + server-rendered HTML + hand-made SVG charts | Few moving parts, no JavaScript build step, easy for a judge to run |
| Mailpit for email | Free local test inbox; the brief forbids real email |

---

## 4. Project organization: every file and folder

```
health-alerts/
├── run.py                 Starts the web app (loads .env first)
├── evaluate.py            Test set → data/eval_results.json
├── snapshot.py            Builds the read-only GitHub Pages copy into docs/ (sample data only,
│                          AI summaries taken from the last evaluate.py run, so it works with no API key).
│                          Also copies design-plan.html, so the plan is on the public site
├── config.json            Alert levels and emergency words (edit to change rules)
├── requirements.txt       flask, anthropic, openpyxl, python-dotenv
├── .env.example           Template for secrets (copy to .env, never commit .env)
├── .gitignore             Keeps .env, .venv, caches and logs out of git
├── README.md              Short how-to for judges
├── PLAN.md                Build plan to the deadline
├── DOCUMENTATION.md       This file
├── VIDEO_AND_NOTE.md      Video script and submission note
├── healthalerts/          The Python package (the real logic)
│   ├── rules.py           Data loading + rules engine
│   ├── ai.py              Facts, Claude call, checker, template, cache
│   ├── mailer.py          Email building and sending
│   └── app.py             Flask routes + SVG charts
├── templates/             HTML pages (Jinja2)
│   ├── base.html          Shared layout: disclaimer bar, menu
│   ├── index.html         Dashboard
│   ├── patient.html       One patient's week
│   ├── add.html           New check-in form + presets
│   ├── levels.html        Test different alert levels
│   └── quality.html       AI quality / test results
├── static/style.css       Page styles
├── data/
│   ├── sample_data.xlsx       The given data (never edited)
│   ├── eval_results.json      Output of evaluate.py (committed, shown on /quality)
│   ├── extra_checkins.json    Added check-ins (git-ignored)
│   ├── sent.json              Log of sent emails (git-ignored)
│   └── summary_cache.json     AI summary cache (git-ignored)
├── docs/                  Static snapshot for GitHub Pages (generated)
├── brief/                 The brief PDF + original data file
└── project-5/             Duplicate of brief/ (planned for removal)
```

---

## 5. Data: what goes in

`data/sample_data.xlsx` has 4 tabs:

| Tab | Contents |
|---|---|
| Read first | The general rules (usual level, blanks, missed days, one email per check-in) |
| Patients | ID and a short description (e.g. "Age 72, lives alone") |
| Check-ins | Patient, Date, Mood (1–5), Pain (0–10), Sleep (hours), Symptoms |
| Alerts | The four alert rules |

**Data quirks the code must handle** (these are deliberate traps in the data):
- **P007, Dec 5**: pain is blank → skipped, not 0.
- **P009, Dec 2**: mood is blank, and it's inside the first 3 days → the usual mood is averaged from **2** answers.
- **P008, Dec 5**: no row → missed day. Dec 4 and Dec 6 count as "two in a row".
- **P010, Dec 2**: "Fainted" on a **baseline** day → still an alert (emergency words count on any day).

**How loading works (`rules.load_data`):**
1. Open the workbook read-only (`openpyxl`, `data_only=True` gives values, not formulas).
2. `Patients` tab → `{id: description}`.
3. Each `Check-ins` row → a `CheckIn` object. `_num()` turns empty cells or text into `None` and numbers into `float`. Dates are cut to `YYYY-MM-DD`.
4. Any `None` in mood/pain/sleep is recorded as a "problem" string, shown on the dashboard.
5. Added check-ins from `extra_checkins.json` are appended with `source="added"`.
6. Everything is sorted by (patient, date), so "first 3" and "in a row" mean the right thing.

---

## 6. The rules engine: the logic behind every calculation

All in `healthalerts/rules.py`. Settings come from `config.json`, merged over `DEFAULT_CONFIG` by `load_config()`.

### 6.1 Usual level: `baseline(cs, n=3)`
For each measure, take the first 3 check-ins, **drop blanks**, and average the rest:

```
usual[m] = sum(values that are not blank) / count(values that are not blank)
```
If all 3 are blank, the usual level is `None` and that measure can't alert. It also stores `m_n` (how many answers were used), e.g. P009's `mood_n = 2`.

### 6.2 Per check-in: `evaluate_patient(cs, cfg)`
The function walks the check-ins in date order. `i` is the 1-based number; check-ins 1 to 3 are **baseline**.

For **every** check-in (baseline too):
- `missing` = which measures are blank.
- **Emergency check** → `find_emergency(symptoms, words)`.

Only for check-ins **after** the baseline:
- `changes[m] = value − usual` for each measure that has both.
- **Pain alert** if `pain − usual ≥ 3`
- **Mood alert** if `usual − mood ≥ 2`
- **Sleep alert** if `usual − sleep ≥ 2.5` **and** this is the 2nd (or later) such check-in in a row.

**Why `− 1e-9`?** Computers store decimals in binary, so 7.3333… − 4.8333… might come out as 2.4999999999 instead of 2.5. Subtracting a tiny amount (`1e-9`) from the threshold makes "exactly at the level" count as reaching it, as the brief says ("3 **or more**").

### 6.3 The sleep streak: the trickiest rule
```python
if usual - sleep >= 2.5:   sleep_low_streak.append(checkin)   # another low night
else:                      sleep_low_streak = []              # good night breaks the streak
if len(sleep_low_streak) >= 2:  → sleep alert (names the previous check-in too)
```
- A **missed day** has no row, so it never enters the loop and doesn't break the streak. That's how P008's Dec 4 and Dec 6 count as "in a row".
- A **blank sleep answer** is skipped too (the `if s is not None` guard), so it neither adds to nor breaks the streak. This choice is tested in `evaluate.py`.
- Only check-ins after the baseline count towards the streak.

### 6.4 Emergency words: `find_emergency()` and `_norm()`
1. `_norm()` lowercases the text, turns **every apostrophe look-alike** (`’ ‘ ʼ ′ ´` and the backtick `` ` ``) into `'`, turns **hyphens into spaces**, and collapses spaces. So "I CAN’T  BREATHE", "can`t breathe" and "Chest-pain" all match.
2. For each listed phrase it also tries variants: without the apostrophe ("cant breathe"), "cannot breathe", and "can not breathe".
3. **Negation flag:** if the 10 characters before the match end with "no ", "not ", "without ", "denies " or "never ", the hit is marked `negated`. It **still alerts** (missing a real emergency is worse than one extra email), but the email says "please read it".

### 6.5 Slow changes the rules miss: `watchlist()`
For each measure, it looks for **2 or more check-ins in a row** where the change is at least **2/3 of the alert level** but no alert fired:
- pain: +2 or more (2/3 of 3)
- mood: −1.33 or more (2/3 of 2)
- sleep: −1.67 h or more (2/3 of 2.5)

Example: P004's pain is +2 for three days, so it goes on the watch list. These are **shown on the dashboard, never emailed**, because the brief's rules don't cover them.

### 6.6 Most urgent first: `urgency()`
Each alert adds points:
- emergency (not negated): **100**
- emergency (negated): **50**
- other alerts: **10 + size of the change** (pain +4 gives 14)

Patients are sorted by total points, highest first. (The dashboard's alert list uses a similar per-row score in `app.index`.)

### 6.6b Checking a new check-in: `entry_problems()`
Before a check-in added in the app is saved, `rules.entry_problems(entry, patients, checkins, cfg)` returns a list of problems. If the list isn't empty, the form shows them and nothing is saved.
- The patient must exist.
- The date must be a real date in the form `YYYY-MM-DD`.
- There can only be **one check-in per patient per day**.
- The date can't fall **inside the first 3 check-ins**, because that would quietly change the usual level.
- Each number must be in range (`LIMITS`): mood 1 to 5, pain 0 to 10, sleep 0 to 24. A blank is allowed.

**Why:** a typing mistake (pain 70) would otherwise create a false alert or ruin the averages.

### 6.7 Putting it together: `run_all(cfg)`
Returns a dictionary with: `cfg`, `patients` (each with `baseline`, `results`, `alerts`, `watch`, `peak` = biggest change after baseline, `urgency`, `missed_days`), `problems`, `n_checkins`, `n_alerts`. Every page calls this fresh.

### 6.8 Number formatting: `fmt()` and `r1()`
- `fmt(7.3333)` → `"7.3"`, `fmt(4.0)` → `"4"`, `fmt(None)` → `"blank"`.
- The same formatted strings go to the page, the email **and** the AI facts. That's why the checker can compare numbers as text.

---

## 7. Worked examples: all ten patients by hand

Alert levels: pain +3, mood −2, sleep −2.5 h (two in a row).

| Patient | Usual level (first 3) | What happens after day 3 | Result |
|---|---|---|---|
| P001 | mood 3.7, pain 2.7, sleep 7.2 | Biggest change: pain +0.3 | No alert |
| P002 | mood 3.3, pain 4.3, sleep 6.5 | Pain goes down | No alert |
| P003 | pain **2** | Dec 5 pain 6 (+4), Dec 6 pain 6 (+4) | **2 emails** (pain) |
| P004 | pain **3** | Pain 5 three days running (+2, under +3) | No alert, **watch list** |
| P005 | mood **4**, sleep **7.3** (7.5, 7, 7.5) | Dec 4 sleep 4.5 (−2.8, 1st low). Dec 5 mood 2 (−2) + sleep 4.5 (2nd low) → both alerts. Dec 6 mood 2 (−2); sleep 5 is only −2.3, so the streak ends | **2 emails** (Dec 5: mood + sleep in one email; Dec 6: mood) |
| P006 | pain 7.3 | Small changes | No alert |
| P007 | pain **4** | Dec 5 pain **blank** (skipped). Dec 6 pain 7 (+3, exactly at the level) | **1 email** (pain) |
| P008 | sleep **7** | Dec 4 sleep 4.5 (−2.5). Dec 5 **missed**. Dec 6 sleep 4 (−3) → 2 in a row | **1 email** (sleep) |
| P009 | mood **4** (from 2 answers, Dec 2 blank) | Dec 4 mood 2 (−2) | **1 email** (mood) |
| P010 | — | Dec 2 (a baseline day!) "Fainted in the kitchen this morning" | **1 email** (emergency) |

**Total: 8 emails for 6 patients.** We confirmed this twice: with the app, and with a separate script written from the Excel rules alone.

---

## 8. The AI layer: how summaries are written and checked

All in `healthalerts/ai.py`.

### 8.1 Facts: `facts_for(patient, result)`
Builds a small JSON object, the **only** source the AI may use:
```json
{
  "patient_id": "P005",
  "checkin_date": "2026-12-05",
  "alerts": [
    {"type": "mood",  "today": "2", "usual_level": "4", "change": "down 2"},
    {"type": "sleep", "today": "4.5 hours", "usual_level": "7.3 hours", "change": "down 2.8 hours",
     "previous_checkin": {"date": "2026-12-04", "sleep": "4.5 hours"}, "in_a_row": "2 check-ins in a row"}
  ],
  "missing_answers": [],
  "other_answers_today": {"pain": "1"},
  "symptom_text": "Feel low, not eating much"
}
```
All numbers are already formatted by `fmt()`, so the AI doesn't need to do any maths, and the checker can compare text.

### 8.2 The prompt (`SYSTEM`)
It tells Claude to write 2 or 3 plain sentences, start with the patient ID and date, use only the numbers given, and **write the measure's name before its numbers** ("pain was 6, up 4 from the usual 2"), finishing one measure before starting the next. It must also name every alert, quote emergency text exactly, mention missing answers, and **never** guess a cause or diagnosis or suggest any action. The "name before numbers" rule is what lets the checker know which number belongs to which measure.

### 8.3 The Claude call: `_ask_claude(facts, feedback)`
- Model: `MODEL` (set at the top of `ai.py`); `max_tokens=2000`; low effort (a short task).
- On a retry, the list of problems from the checker is added to the message ("Your last summary failed these checks…").
- If Claude refuses, it raises an error so the template is used.

### 8.4 The checker: `check_summary(text, facts)` → list of problems
The checker works in three steps.

**Step 1: clean the text (`_plain`).** It removes everything that isn't a claim about the measures: the quoted patient text, the dates (in any form, e.g. "2026-12-05", "Dec 5", "December 5th"), "out of 10", and "2 check-ins in a row". Number words become digits ("seven" → "7"), so a wrong number can't hide as a word.

**Step 2: find each measure's numbers (`metric_facts`).** For each measure it builds the allowed numbers *by role*: `today`, `usual`, `change`, the direction (`up`), and for sleep the `previous` night.

**Step 3: split and check.** The cleaned text is cut at each "mood", "pain" or "sleep". The numbers after "pain" must be pain numbers, and so on.

| Check | Catches |
|---|---|
| Names the patient | Wrong patient |
| Emergency text quoted exactly | Changed or shortened patient words |
| A number before any measure name | A number that floats free, e.g. "the average this week is 4.3" |
| Every number belongs to **its** measure | Made-up numbers, numbers moved between measures, an invented "mood was 5" |
| "usual … N" must be the usual level | **Swapping today and usual** ("pain was 2, up from the usual 6") |
| "up/down/by N" or "N above/below" must be the change | Wrong change size ("up seven") |
| Direction words must match | **Wrong direction** ("down 4" when pain went up) |
| Every alert named, with today's number and the usual level | Missing alert or missing numbers |
| Missing answers mentioned with "not given / missing / blank / …" | **Hidden missing answer** (a quote like "Chest pain" no longer counts as mentioning pain) |
| `BANNED` regex list | Diagnosis, cause or advice: diagnos, treat, clot, infection, likely, "could indicate", "should call", recommend, 911, … |
| 4 sentences at most | Too long |

An empty list means it passed. Duplicate problems are removed.

**Worked example** (P003, Dec 5: pain today 6, usual 2, up 4):
- "P003, check-in 2026-12-05: pain was 6, up 4 from the usual level of 2." → passes.
- "… pain was 2, up from the usual 6." → fails: "says the usual level is 6, but it is 2".
- "… pain was 6, down 4 …" → fails: "said it went the wrong way".

### 8.5 The full loop: `summarize(facts)`
```
key = sha256(facts)[:16]   → if cached AND it still passes check_summary, return it
                             (cached summaries are re-checked on every use, so a stricter checker
                              can't be bypassed by an old cache)
if AI is available:
    try 1: ask Claude → check → pass? source="ai"
    try 2: ask again with the problems → check → pass? source="ai_retry"
otherwise (or both failed / error): template_summary(), source="template"
save to the cache (template results are only cached when AI is off)
```
`have_ai()` is true if `ANTHROPIC_API_KEY` (or an auth token) is set, or an `ant auth login` credentials file exists.

### 8.6 Template summary
A plain sentence built only from facts, e.g. *"P003, check-in 2026-12-05: pain was 6, up 4 from the usual 2."* It always passes the checker, so the nurse always gets correct information.

### 8.7 Why this counts as good AI use
The AI does the part it's good at (readable language), code does the part that must be exact (numbers, rules), and the checker proves the AI didn't break anything. The email always shows the rule results next to the AI text, so a nurse can compare them.

---

## 9. Emails: the test inbox

`healthalerts/mailer.py`
- Sends via SMTP to `SMTP_HOST:SMTP_PORT` (default `127.0.0.1:1025` = Mailpit; `127.0.0.1` instead of `localhost` avoids a slow name lookup on Windows), to `care-team@test.local`. These can be overridden in `.env` but always point at a test inbox.
- **Subject:** `URGENT Health alert: P010 (Emergency) 2026-12-02` (the "URGENT" prefix only appears for emergencies).
- **Body (HTML + plain text):** disclaimer → heading → "What changed" (the summary) → source label + check result → "Rule results (from code, not AI)" → blank answers → the patient's own words → disclaimer again.
- One email per check-in that alerts; two alerts on one check-in are listed in the same email.
- `app.send_all` keeps a log in `data/sent.json` so the same alert isn't sent twice (unless "resend" is chosen).

---

## 10. The web app: pages, routes and request flow

`healthalerts/app.py` (Flask). Every route calls `rules.run_all()` fresh.

| Route | Method | What it does | Template |
|---|---|---|---|
| `/` | GET | Dashboard: check-ins loaded, blank answers, missed days, alerts (most urgent first), all-patients table, watch list | `index.html` |
| `/patient/<id>` | GET | One patient's week: 3 SVG charts + a table of changes | `patient.html` |
| `/send` | POST | Summarise and email every unsent alert (or one, via `only`) | redirects to `/` |
| `/reset` | POST | Delete added check-ins and the sent log | redirects to `/` |
| `/add` | GET/POST | Add a made-up check-in (with tricky presets). It's checked by `rules.entry_problems` first; problems are shown and nothing is saved | `add.html` |
| `/levels` | GET | Re-run the rules with other levels from the URL, compare with the defaults; **sends nothing**. Values outside 0 to 24 (or a streak length outside 1 to 4) are ignored | `levels.html` |
| `/quality` | GET | Shows `data/eval_results.json` and the sent log | `quality.html` |

**Charts (`chart()`):** pure SVG built in Python. It draws a grey band for the 3 baseline days, a dashed grey line for the usual level, a dashed red line for the alert level, a gap with the label "missed" or "blank" for missing data, and big red dots on check-ins that set off an alert.

**Shared values** (`inject()` context processor): the disclaimer, AI on/off, the model name and the Mailpit link go to every page. `base.html` puts the disclaimer bar at the top of every page.

**Request flow example (clicking "Send all alerts"):**
browser POST `/send` → `run_all()` → for each alert not yet sent: `facts_for` → `summarize` (Claude + checker) → `build` → `send` (SMTP to Mailpit) → write `sent.json` → redirect to `/` with a message.

---

## 11. Testing and evaluation

`python evaluate.py` (add `--no-ai` to skip Claude). Results go to `data/eval_results.json` and show on `/quality`.

| Part | What it proves |
|---|---|
| **Expected results, all 10 patients** | Written by hand from the Alerts tab **before** running the code. The code must match exactly |
| **11 tricky cases** | Curly apostrophe, backtick apostrophe, hyphen ("Chest-pain"), capitals, exactly at the level, just under it, one bad night, blank pain, blank sleep in the middle of a streak, two alerts on one check-in, negation |
| **15 checker cases** | 12 planted bad summaries must be **caught**: wrong number, made-up average, diagnosis, advice, missing usual level, wrong patient, swapped today/usual, wrong direction, made-up mood, wrong number as a word, wrong date, hidden missing answer. 3 good ones must **pass** |
| **Real AI summaries** | Every alert summarised by Claude, with every attempt and its problems recorded. With `--no-ai`, the last real AI run is kept and its texts are **re-checked** against the current checker |

Latest result: 21/21 rule tests, 15/15 checker tests, 8/8 AI summaries passed on the first try.

---

## 12. Running it, settings, and troubleshooting

### Run
```bash
uv venv --python 3.12 .venv            # needs Python 3.10+ (macOS system Python is 3.9)
uv pip install --python .venv/bin/python -r requirements.txt
cp .env.example .env                   # add ANTHROPIC_API_KEY (optional)
mailpit                                # test inbox at http://localhost:8025
.venv/bin/python run.py                # dashboard at http://localhost:5050
.venv/bin/python evaluate.py           # test set
.venv/bin/python snapshot.py           # rebuild docs/ for GitHub Pages
python -m healthalerts.rules           # print the rule results in the terminal
```

### Change an alert level
Edit `config.json` (e.g. `"pain_up": 2`) and reload the page. To preview without changing anything, use **Test alert levels** (`/levels?pain_up=2`).

### Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `No matching distribution found for anthropic>=2.0` | Python too old. Use 3.10+ (see Run) |
| "AI off (no API key)" in the header | Put `ANTHROPIC_API_KEY` in `.env` and restart |
| "Could not reach the test inbox" | Mailpit isn't running. Start it, or `docker run -p 8025:8025 -p 1025:1025 axllent/mailpit` |
| Same summary every time | It's cached in `data/summary_cache.json`. Delete the file to regenerate |
| Old added check-ins still showing | Click "Reset demo" |

---

## 13. Change log

Newest first. Each entry: **what** changed, **why**, **files**, and **what to learn**.

### 2026-12-30 · The "More" menu is gone from the nurse site
- **What:** the top bar now shows only **Who needs help**, **Who is free** (lead nurse), **Emails** and **Patient side**. The "More" menu (Show the working, Try other rules, Can we trust the AI?) is removed. Those pages still open by their address (`/working`, `/levels`, `/quality`), but nothing in the bar links to them.
- **Why:** the user asked for a simpler top bar.
- **Files:** `templates/base.html`
- **Tests:** 116/116.

### 2026-12-30 · "Who are you?" comes first on the nurse site
- **What:** if nobody has picked a nurse in this browser yet, every nurse page (dashboard, Who is free, a patient's page, the nurse board) opens the **Who are you?** page first: Nurse 1, Nurse 2, Nurse 3 or Lead nurse. After picking, they go to the page they asked for. The Project guide stays open to everyone. The patient side (5051) is unchanged.
- **Also:** the 3 teammate commits after `b7b5000` were reverted (commit `f0e16a0`), at the user's request.
- **Why:** the user wanted the picker to be the first page, not a view-only dashboard.
- **Files:** `healthalerts/app.py`, `evaluate.py`
- **Tests:** Nurses 116/116 (new: a fresh browser gets "Who are you?" first, then the page it asked for; the guide stays open).

### 2026-12-30 · "Add one check-in yourself" works from an empty dashboard
- **What:**
  - **Earlier days arrive first.** If you add a check-in for a patient whose week wasn't sent yet, their earlier check-ins are sent first (any red ones are emailed as they arrive). That way the new check-in has a day before it to be compared with. Before this, after Reset, Patient 1 with pain 9 came out green because there was nothing to compare with.
  - **No double days.** The "already has a check-in on that day" check now looks at the whole file, sent or not. You can't add Dec 3 for a patient whose Dec 3 is still unsent.
  - **The date fills itself.** The form suggests the day after the chosen patient's newest check-in, and updates when you pick another patient. The examples do the same. Example 4 ("I'm dying") now uses Patient 4, so it no longer clashes with example 2 on Patient 2's Dec 8.
- **Live check:**
  - Patient 1 pain 9 (was 1): red, emailed to Nurse 1.
  - Example 2 ("no chest pain"): red, URGENT, the patient's text quoted in full.
  - Example 3: red, URGENT ("can't breathe" plus pain 7 → 10).
  - Example 4: yellow (worrying words).
  - Patient 18 pain 1 → 2: yellow.
  - Patient 19 same as the day before: green.
  - Adding the same day twice, or a day already in the file: refused.
- **Files:** `healthalerts/app.py`, `templates/add.html`, `evaluate.py`
- **Tests:** Nurses 115/115 (3 new tests for the form).

### 2026-12-30 · Every nurse hears who took a red patient; 10 made-up patients, balanced
- **What:**
  - **"Being treated" email:** when a nurse takes a red patient (Take on the dashboard, Take from their own list, or the lead nurse's Assign), one email goes to **every nurse and the lead nurse**: "Patient 10 is being treated by Nurse 1". It includes the alert and the disclaimer. The dashboard's email panel shows it with a green **Taken** pill. Yellow patients don't trigger it. The red card's email link still opens the alert email.
  - **Made-up data:** `make_more_data.py` now makes **10** patients (Patient 11 to 20) instead of 20, built for the last-2-days rule: **4 red** (Patient 11 pain 2→6, Patient 12 "chest pain", Patient 13 mood 4→2, Patient 14 sleep 7→4), **3 yellow** (small jumps), **3 green** (Patient 20 was red on Dec 4, then back to normal). It's on by default, so the demo has 20 patients.
- **Live run (Send all 20 weeks):** 10 red emails as the week arrives. At the end of the week: 5 red, 3 yellow, 12 green. When Nurse 1 took Patient 10, one email went to n1, n2, n3 and lead.
- **Why:** so no two nurses go to the same red patient, and the demo has an even spread of colours.
- **Files:** `healthalerts/mailer.py`, `healthalerts/app.py`, `templates/index.html`, `templates/add.html`, `make_more_data.py`, `data/more_data.xlsx`, `healthalerts/rules.py`, `README.md`, `evaluate.py`
- **Tests:** Nurses 112/112. New tests: one email to all four addresses when a red patient is taken, none for yellow; the made-up patients end 4 red / 3 yellow / 3 green. In tests, emails go to a list, never to the real inbox.
- **Learn:** an exact three-way split of 10 isn't possible, so it's 4/3/3, with the extra one red to show the new email.

### 2026-12-30 · Red, yellow, green from the last 2 days
- **What:** a new setting in `config.json`, `"compare_to": "previous"` (now on). Each check-in is compared with the patient's **check-in before it**, not with their usual level:
  - **Red** = a **big jump**: pain up 3+, mood down 2+, sleep down 2.5 h+ since the day before, or emergency words. Emailed to one nurse when it arrives.
  - **Yellow** = a **small jump** (a third of the red jump: pain up 1+, mood down 0.7+, sleep down 0.8 h+), a blank answer or worrying words. Not emailed.
  - **Green** = **no jump**: the same or better than the day before. Not emailed; just acknowledge.
  - The patient's colour is their **newest** check-in (the last 2 days). Emergency words stay red until a nurse sees the patient.
  - Circles show **Before → Today**. Patient cards show the last 2 days with the week average below them, and the jumps from earlier in the week.
  - Emails say "before 7.5 h" and the AI writes "from the previous 7.5". The checker accepts "previous" as the reference number.
  - "Send week" sends check-ins one at a time, so each one is "today" when it arrives.
- **Sample result (Send all 10 weeks):** 5 red emails as the week arrives (Patient 10 fainted on Dec 2; Patients 5, 8 and 9 on Dec 4; Patient 7 on Dec 6). At the end of the week only Patient 10 is red; the other 9 are green, because by Dec 6 → 7 nobody jumps.
- **Why:** the user asked for colours from the last 2 days instead of the whole week.
- **Brief note:** the brief's own rule (usual = average of the first 3 check-ins; sleep twice in a row) is still in the code. `"compare_to": "usual"` brings it back. The tests run both: every brief test uses `"usual"`, and 5 new tests cover `"previous"`. With `"previous"`, Patient 3 (pain 2 → 4 → 6, never 3 in one day) is not red; under the brief he is.
- **Files:** `config.json`, `healthalerts/rules.py`, `healthalerts/app.py`, `healthalerts/ai.py`, `healthalerts/mailer.py`, `templates/add.html`, `templates/index.html`, `templates/_gauge.html`, `static/style.css`, `evaluate.py`
- **Tests:** Rules 21/21, Checker 15/15, Nurses 111/111, Attack 748/748, AI 8/8.
- **Learn:** keep a rule change behind a setting, so the old behaviour stays one line away and both can be tested.

### 2026-12-30 · One card per patient, everywhere
- **What:**
  - **Patient side:** the 69-button grid is replaced by **10 patient cards**. Each shows the patient's **week average** (mood, pain, sleep) next to their usual level, their **one colour** (red if any check-in is an alert, else yellow if any small change, else green), why, and their alert lines. **Send week** sends that patient's check-ins in date order; **Send all 10 weeks** sends everyone's. Red alerts are emailed as they arrive.
  - **Nurse dashboard:** each patient appears **once**, in Red, Yellow or Green, using the **same card** with circles for all three (red: the alert values; yellow: the values that moved; green: usual → week average). Red cards keep their email link. Green cards have **Acknowledge** (no nurse taken). Below: *With a nurse now* and *Done today* (helped or acknowledged). "Other patients" is gone. The top circle counts patients per colour and names them.
  - A nurse who helped a patient has seen their clean check-ins up to that visit (no need to acknowledge them again).
- **Why the colour is not the average:** an average hides alerts (Patient 3's pain 6 averaged with 2s is about 3.4, no alert; Patient 10's "fainted" disappears), which would break the brief's step 3. So the week average is shown for reading, and the colour comes from the check-ins one by one, as the brief's rules say.
- **Files:** `healthalerts/app.py`, `templates/add.html`, `templates/index.html`, `static/style.css`, `evaluate.py`
- **Tests:** 106/106 (patient-side tests rewritten: 10 cards, 6 red / 1 yellow / 3 green; green and yellow weeks not emailed; Patient 3's two alerts emailed; one card per patient; red first; acknowledge).

### 2026-12-30 · The circle counts red and yellow check-ins; New check-ins is a plain list
- **What:**
  - The circle at the top counts **check-ins**: every red alert, every yellow small change, and the green check-ins still to acknowledge. The middle number is red + yellow. Each line names the patients ("2 red alerts · Patient 3", "4 yellow small changes · Patient 3, Patient 4"). Yellow is now yellow in the circle (it was orange).
  - The **You** box shows the top-priority patient (red first, then yellow) with Take.
  - **New check-ins** is a plain list (no links): patient, date, colour, and whether it was emailed.
  - The alert cards open the patient's page. There the accept box shows the colour (Red / Yellow / Green). A yellow patient's buttons are locked, with "Red first: Patient 3 has an alert and no nurse yet", while any red patient has no nurse. Yellow-only patients can now be accepted from their page.
- **Why:** the user wanted the circle to show all red and yellow alerts, the top box to show the highest-priority patient, and New check-ins to be just a list.
- **Files:** `healthalerts/app.py`, `templates/index.html`, `templates/patient.html`, `static/style.css`
- **Tests:** 106/106.

### 2026-12-30 · A patient can be red and yellow at once; "Everyone else" replaced
- **What:**
  - A patient whose check-ins went red, yellow, red, yellow showed only under Red: their yellow check-ins were hidden. Now they also show under Yellow, marked **"Also red ↑ one visit covers both"** with a link up to the red card. The nurse who takes the red patient covers the yellow check-ins too (no second Take), and these cards don't count twice in the totals.
  - **"Everyone else"** (a grid of dashed circles) is gone. In its place, **Other patients**, in labelled rows of small chips: *No check-in yet*, *All clean (only green check-ins)*, *Helped today*.
- **Why:** the user sent a red → yellow → red → yellow patient and saw no yellow; and "Everyone else" didn't say who those people were.
- **Files:** `healthalerts/app.py`, `templates/index.html`, `static/style.css`, `evaluate.py`
- **Tests:** nurses 106/106. New: Patient 3 with Dec 4 (yellow) and Dec 5 (red) is under Red and under Yellow with "Also red".
- **Learn:** don't make a patient choose one box when their check-ins tell two stories; show both, and make the action happen once.

### 2026-12-30 · Project guide matches red, yellow and green
- **What:** "Who is seen first?" now explains red, yellow and green like the dashboard does. The list of design colours is gone.
- **Files:** `templates/guide.html`

### 2026-12-30 · Red, yellow and green: alerts first, small changes next, clean check-ins just acknowledged
- **What:** every check-in now gets a colour (`rules.colour()`):
  - **Red = alert**, by the brief's rules (unchanged): pain 3+ above usual, mood 2+ below, sleep 2.5+ h below twice in a row, or emergency words. **Only red is emailed** (Mailpit). On the dashboard each red card shows its email ("URGENT email to Nurse 1 ↗" opens it in Mailpit).
  - **Yellow = small change**: no alert, but at least two thirds of the way to an alert line (`small_change: 0.66` in `config.json`: pain +2, mood −1.3, sleep −1.7 h), a blank answer, or worrying words. Not emailed.
  - **Green = clean**: nothing near a line. Not emailed. A nurse presses **Acknowledge** (or "Acknowledge all"); it records who and when (`data/acks.json`). No nurse is taken.
- **Dashboard:** three boxes, red → yellow → green, each with a count and a line saying what goes there. The ring counts red, yellow, green, helped and no check-in yet. The You box offers the next red patient, or yellow when no red is waiting.
- **Red first:** while any red patient has no nurse, yellow patients can't be taken (the button says "Red first"; the server refuses too). The old rules still hold: one nurse per patient, one patient per nurse, emergencies first.
- **Patient side:** the grid and messages use the same colours ("Red: … emailed", "Yellow: small change, no email", "Green: clean, no email"), and the rules box explains all three.
- **Fixed:** the class name `tg` was already used by an old toggle style, which broke the green box layout. Renamed to `t-red`, `t-yel`, `t-grn`.
- **Checked live:** sent Dec 1 to 5 for all 10 patients: 4 red (emailed: Patient 10 URGENT, 3, 5, 9), 3 yellow (4, 7, 8), 38 clean check-ins to acknowledge. Mailpit had only the 4 red emails.
- **Tests:** nurses 105/105. New: green not emailed, yellow (Patient 3 pain 4, usual 2) not emailed, red emailed, a yellow patient can't be taken while a red has no nurse, then can, one nurse per patient, Acknowledge records the nurse.
- **Why:** the user wants alerts handled first, small changes next, and clean data only acknowledged, with clear colours and email only for alerts.
- **Files:** `config.json`, `healthalerts/rules.py`, `healthalerts/waiting.py`, `healthalerts/app.py`, `templates/index.html`, `templates/add.html`, `static/style.css`, `evaluate.py`, `README.md`
- **Learn:** the brief's alert rules stay exactly as given (red); yellow and green are extra information on top, never a second set of alert rules.

### 2026-12-30 · Project guide: formulas removed
- **What:** "Logic and maths" is now "Alert logic". It explains the rules with one example in plain words. The rules themselves did not change.
- **Files:** `templates/guide.html`

### 2026-12-29 · Nurse dashboard fully built but starts empty; the patient side sends the check-ins
- **What:**
  - **Reset empties the nurse dashboard again**, but now every part is still there. "Needs a nurse" always shows its three boxes (Emergency, 2 or more alerts, 1 alert), each with a line saying what lands there, e.g. "No emergency right now. A check-in with emergency words … lands here first and is emailed as URGENT." Patients with nothing sent yet show "No check-in yet" in dashed circles.
  - **Patient side, "Send the sample check-ins":** click a patient's next check-in (or "Send all" for a day). The rules check it straight away:
    - **Normal:** not emailed; shows on the nurse dashboard under New check-ins (marked Normal), and the patient stays under Everyone else.
    - **Alert or emergency:** emailed to one nurse in Mailpit (emergencies first, URGENT), shown under Needs a nurse and in the Alert emails panel.
  - Checked live: sent all ten Dec 1 check-ins (all "sets usual level", no email), then Patient 10's Dec 2 "Fainted in the kitchen" (emailed to Nurse 1 as URGENT, in the red Emergency box) and Patient 1's Dec 2 (Normal, under New check-ins only).
- **Why:** the user wants a complete nurse dashboard that starts empty and fills up from the patient side, the way the brief describes: the rules decide who gets an alert, and alerts are emailed.
- **Files:** `healthalerts/app.py`, `templates/index.html`, `templates/add.html`, `static/style.css`
- **Learn:** an empty screen should still show its structure and say what will appear there. Then "empty" reads as "waiting", not "broken".

### 2026-12-29 · Project guide: overview follows the brief
- **What:** the overview now shows the problem, who it's for, the alert rules, the four must-haves with links, tricky cases, extras and the four scoring areas. On a computer with the private `data/team.json`, the Team page comes first.
- **Files:** `templates/guide.html`, `healthalerts/app.py`

### 2026-12-29 · Nurse dashboard keeps all the sample data; patient side tests any sample check-in
- **What:** the previous change emptied the nurse dashboard after Reset, which made it look like it was gone. Now:
  - The **nurse dashboard (5050)** always shows every sample patient, as before (6 of 10 need a nurse).
  - The **patient side (5051)** grid is called **Test the sample data**. Click any check-in, in any order, to test it. The tool runs the rules and says "Normal: no alert, so no email", or "It set off an alert, so the tool emailed Nurse 1:" with the summary. Clicking an alert again says it was already emailed (one email per alert). "Test all" tests a whole day. Emailed alerts get a ✓.
  - **Mailpit (8025)** stays its own address, the test inbox, where the alert emails land.
  - Reset clears the sent log and the nurses and keeps all the data. The dashboard box says "N alerts not emailed yet" (not "not played").
  - The one-at-a-time mode is still in the code (`data/arrived.json`) and covered by tests, but nothing in the screens turns it on.
- **Why:** the user wants the nurse dashboard there with its patients, the patient side for testing the sample data, and Mailpit separate.
- **Files:** `healthalerts/app.py`, `templates/add.html`, `templates/index.html`, `static/style.css`, `evaluate.py`
- **Learn:** "empty" in a demo reads as "broken". Keep the main screen full and put the testing on its own page.

### 2026-12-29 · Patient side: the brief's alert rules, and every sample check-in as a button; the nurse dashboard starts empty
- **What:**
  - **"Play the sample check-ins" is gone.** In its place, the patient side lists **every check-in in the sample file** as a button in a grid: one row per patient, one column per day (Dec 1 to 7), showing mood, pain, sleep, the patient's words, and what the rules will say (sets usual level / normal / normal but worrying words / alert / emergency). A missed day shows as a striped "No check-in".
  - **One at a time.** After **Reset** nothing has arrived, so the nurse dashboard is empty ("0 of 10 patients need a nurse"; each patient circle says "No check-in yet"). Clicking a patient's next check-in sends it: the tool checks it straight away. A normal one shows under New check-ins; an alert is also emailed to one nurse. "Send all" on a day sends every patient's next check-in for that day. A later check-in can't jump ahead, so the first 3 still make the usual level.
  - **"When is it an alert?"** box at the top, read from `config.json`: usual level = average of the first 3 check-ins; alert if pain is 3 or more above usual, mood 2 or more below, sleep 2.5 h or more below on 2 check-ins in a row, or the patient writes chest pain / can't breathe / fainted; anything else is a normal check-in. Each patient's row also shows their usual level and their own alert lines (for example "Alert if pain 5 or more"), and says when a line can't be reached (Patient 6's pain line is 10.3, over the scale).
  - How it works: `data/arrived.json` (git-ignored) lists the sample check-ins sent so far, in order. When that file exists, `rules.load_data()` only loads those. Delete it and every sample check-in counts again (the tests and the guide page use the whole file).
- **Why:** the user wants to test every sample check-in themselves, starting from an empty nurse dashboard, and to see exactly which numbers make an alert and which are normal.
- **Files:** `healthalerts/rules.py` (`ARRIVED`, `arrived()`, `mark_arrived()`, `load_data(gate=)`), `healthalerts/app.py` (`_sample_plan()`, `/arrive`, `_after_checkin()`, Reset starts empty), `templates/add.html`, `templates/index.html`, `static/style.css`, `evaluate.py`, `README.md`, `VIDEO_AND_NOTE.md`, `.gitignore`
- **Tests:** nurses 100/100. New: the rules box is shown; all 69 sample check-ins are in the grid; after Reset nothing needs a nurse; a later check-in can't jump ahead; a normal check-in isn't emailed; Patient 3's Dec 5 check-in (pain 6, usual 2) is emailed; Send all sends a whole day. Checked live too: Patient 10's Dec 1 check-in said "Normal", their Dec 2 check-in ("Fainted…") was emailed to Nurse 1 as URGENT.
- **Learn:** the alert answer for each check-in can be worked out ahead of time from the whole file, because a check-in's result depends only on the first 3 check-ins and the one before it. So the grid can say "this one will alert" before you click it, and clicking proves it.

### 2026-12-29 · Project guide rebuilt: seven short pages
- **What:** the long page is now Overview, Workflow, Architecture, Logic and maths, AI and checker, Results, and Technology, shown one at a time. Each idea has a plain sentence with the formula or file beside it. Repeats are gone.
- **Private page:** a computer with `data/team.json` (git-ignored) also shows a Team page. Never push that file: the brief says to leave names out of everything.
- **Files:** `templates/guide.html`, `healthalerts/app.py`, `.gitignore`, `evaluate.py`

### 2026-12-29 · Project guide: tools and technology added, to-do list removed
- **What:** a new part lists every tool, what it does here and why we picked it. The to-do list is gone and every part is green, because everything in the guide is built.
- **Files:** `templates/guide.html`

### 2026-12-29 · Project guide: architecture, system design, computation method and logic
- **What:** four technical parts added: an architecture diagram, the design choices and why, every formula with a real worked example (P005's sleep, worked out by the tool), and the alert, priority and nurse logic step by step. Removed the page list, the build history and repeats.
- **Files:** `templates/guide.html`, `healthalerts/app.py`

### 2026-12-29 · Patient side on its own address; the dashboard is every nurse's home; Mailpit on the dashboard; UI fixes
- **What:**
  - **Two addresses, one tool.** `run.py` starts the same app on two ports: **5050 = nurse dashboard**, **5051 = patient side**. A `before_request` hook (`_split_sites()` in `app.py`) uses the port. On 5051, `/` is the check-in page and only patient pages exist (check-in, Play, Reset, More patients); anything else goes back to `/`. On 5050, patient pages redirect to 5051. Both share the same data files and the same lock, so a check-in on 5051 shows on 5050 straight away.
  - **Patient side does the checking.** After a check-in it says what happened: "Normal: no alert, so no email. It shows on the nurse dashboard under New check-ins", or "It set off an alert, so the tool emailed Nurse 1:" followed by the summary. Every alert is emailed (pain, mood, sleep and emergency words), as the brief requires, not only emergencies.
  - **No "My screen".** A nurse's home is the dashboard. The old `/nurse/N1` address (used in alert emails) asks who you are once, then opens the dashboard. `templates/nurse.html` was deleted. The email button now says "Open your dashboard".
  - **Mailpit connected to the dashboard.** A new **Your alert emails** panel reads the nurse's own emails from Mailpit's API (`_inbox()`, search `to:n1@test.local`), newest first, with URGENT in red, unread dots, local times, and a link that opens each email in Mailpit. The lead nurse sees the whole team's. If Mailpit isn't running, the panel says so.
  - **New check-ins panel:** every check-in sent on the patient side, newest first: Normal, worrying words to read, or Alert (what, and which nurse it was emailed to).
  - **Sending lives on the patient side only.** The "Write summary and send" buttons on the patient page and on "Show the working" now point to the patient side.
- **UI fixes found with real screenshots (headless Chrome, as Nurse 1, as the lead nurse and as a new visitor):**
  - "Nurse 3" spilled out of the small circles on the patient cards. The status is now words: "Emailed to Nurse 3", "Nurse 2 is helping", "Waiting · 3 min".
  - "Patient 4" spilled out of the circles under Everyone else and Already helped. The circles are bigger with smaller text.
  - The You box said "Emergency Emergency words…". The level is now a coloured pill, with no repeated word.
  - "▶ More" in the menu sat higher than the other links. Now "More ▾", aligned.
  - The alert groups had mismatched widths (two half rows and one full row). Every group is now a full row with up to 3 cards.
  - On the patient side, the "More made-up patients" text floated over the example tiles, because it shared the class name `more` with the menu dropdown. Renamed to `moredata` and moved above "Or add one check-in yourself".
  - The top row of the dashboard ended short of the row below. Fixed.
- **Why:** the user wanted the patient side separate from the nurses, the dashboard as the nurse's only screen, and the test inbox visible from it. Screenshots showed the layout bugs the user had seen.
- **Files:** `run.py`, `healthalerts/app.py`, `healthalerts/mailer.py`, `templates/base.html`, `index.html`, `add.html`, `patient.html`, `working.html`, `nurses.html`, `who.html`, `templates/nurse.html` (deleted), `static/style.css`, `evaluate.py`, `README.md`, `VIDEO_AND_NOTE.md`
- **Tests:** nurses 93/93. New tests: the nurse site sends Patient side to port 5051, and the patient side has only patient pages. Tests that expected the old "My screen" redirects now expect the dashboard.
- **Learn:** one app can serve two **sites** by checking which port a request came in on. They share code and data with no syncing, and each site only shows its own pages. Also: **look at the real page.** Every one of these layout bugs passed the tests; only a screenshot showed them.

### 2026-12-29 · Project guide with an index, at `/guide`
- **What:** one page with the whole project: workflow, rules, AI, nurses, design, tests, what's done and what's left. Green = done, red = still to do, white = how it works. The index on the left follows you as you scroll.
- **Stays true:** the alert levels, ten-patient results and test scores come from the tool. The text is typed by hand in `templates/guide.html`. `design-plan.html` is the older plan, kept for history.
- **Files:** `templates/guide.html`, `healthalerts/app.py` (`guide()`), `evaluate.py`, `README.md`

### 2026-12-29 · Clean run of the four video steps, against the brief and its rules
- **The run:** reset, test inbox emptied, extra patients off, then each video step as a judge would see it.
  1. **Loading:** "Show the working" shows 69 check-ins loaded, the 2 blank answers left out (not counted as 0) and Patient 8's missed day. ✓
  2. **Usual level and what changed:** Patient 5's page has the first 3 check-ins marked "usual level" and every later change ("Mood 2, usual 4 (down 2)"). ✓
  3. **Who gets an alert, all 10:** a table with all 10 patients, 6 alerted and 4 not, matching the Alerts tab worked out by hand. ✓
  4. **Emails:** Play sent 8 emails (one per alerting check-in, Patient 5's mood and sleep in one email), all written by AI and passing every check, numbers matching the rule results. ✓
  - **Tricky case:** Patient 1, "chest pain", pain left blank. It was emailed straight away as URGENT and said "pain (left out, not counted as 0)". ✓
- **Rules checked on the real output:**
  - SMTP goes only to 127.0.0.1:1025 (Mailpit), to `@test.local` addresses.
  - The disclaimer is on all 11 pages and in every email (text and HTML).
  - No diagnosis or treatment words in any of the 9 summaries.
  - Made-up data only.
  - Results come from the tool.
  - Changing one alert level in `config.json` changes the results, which finalists will be asked to do.
- **Two fixes found by the run:**
  - **Email link:** a nurse clicking "I'm handling this" in a new browser got "Who are you?" and then landed on the dashboard. Now "Who are you?" remembers the page and goes on to it, but only if it's that nurse's own screen.
  - **Emergency routing:** the emergency went to the lead nurse with "No nurse is free" while all 3 nurses had only been *asked* to see routine patients. Now an emergency takes a nurse who was only asked to see a non-emergency patient (the least urgent one), and that patient goes back to the front of the line. A nurse who is with a patient is never interrupted (`_bump_for_emergency()` in `waiting.py`). Which patients get an alert is unchanged: that's the brief's rules. This only changes which nurse gets it.
- **Files:** `healthalerts/app.py`, `healthalerts/waiting.py`, `templates/who.html`, `evaluate.py`, `README.md`
- **Tests:** nurses 91/91. New tests cover the email link, the emergency taking an asked-only nurse with the bumped patient back in line, and a nurse who is with a patient never being taken. One older test story was updated to the new rule; it still tests the same behaviours.
- **Learn:** run the product the way the judges will. Both bugs passed every unit test and only showed up in the real flow.

### 2026-12-29 · Sending alerts moved to the Patient side; nurses only receive them
- **What:**
  - The "Email the nurses" button is gone from the nurse dashboard. A lead nurse who isn't signed in as a nurse sees a small link instead: "8 check-ins not played yet → Patient side".
  - "Try a check-in" is renamed **Patient side**. At the top: **Play the sample check-ins**. It explains that we have no live patients, so this pretends the data file's check-ins just arrived.
  - Pressing Play sends the alerts **one at a time, most urgent first**, in the same order as `_email()` (`_to_play()` in `app.py`). Each row shows the patient, the date and what set it off, then the AI summary typing out, then "Emailed to Nurse 1". It uses the same `/send` + `X-Typing` reply as "Write summary and send", and `static/typing.js` runs both.
  - When everything is sent, the page says so and has **Reset the demo and play again**. Reset now returns to the page it was pressed on.
  - The tests now use their own empty sent log (`web.SENT` points to a temporary file), so they no longer depend on what was sent in the running app.
- **Why:** the patient's check-in is what makes the tool send an email; a nurse only receives it. A send button on the nurse's screen told the wrong story. We still need to show sending working (the brief's main output), so it lives with the other "pretend to be a patient" tools.
- **Files:** `healthalerts/app.py`, `static/typing.js`, `templates/add.html`, `index.html`, `base.html`, `static/style.css`, `evaluate.py`, `README.md`, `VIDEO_AND_NOTE.md`
- **Tests:** nurses 86/86 (new: a nurse's dashboard has no send button; Play lists all 8 sample alerts, the emergency first, and each patient's first alert before their later ones).
- **Learn:** put a control **on the side of the story where the action happens**. The event is "a patient checked in", so the demo control belongs to the patient side, and the nurse side only shows the result.

### 2026-12-29 · The "You" box tells a nurse what to do next
- **What:** the box at the top of a nurse's dashboard now answers "what should I do now?":
  - **Free:** "Your next patient: Patient 21", with the level (Emergency), the reasons, how long they've waited, and a **Take** button. A patient emailed to this nurse comes first ("Emailed to you"); otherwise it's the most urgent patient waiting (`_next_for()` in `app.py`, using the same order as the cards).
  - **Busy:** "You're with Patient 3" and a **Done** button.
  - Always: "You've helped 8 patients today".
  - This replaces the separate "You're with / You're free" banner above the page, so nothing is shown twice.
- **Why:** the box only showed "Nurse 1 · Free", which the nurse already knew.
- **Files:** `templates/index.html`, `healthalerts/app.py`, `static/style.css`, `evaluate.py`
- **Tests:** nurses 84/84 (new: a free nurse's box names the next patient, the emergency first, with Take).
- **Learn:** a status panel should lead to an **action**. "You are free" is a fact; "take Patient 21 next" is the decision the nurse needed.

### 2026-12-29 · A nurse's dashboard shows only their own circle
- **What:** the box at the top of "Who needs help" says **You** and shows only the signed-in nurse (Free or Busy). The lead nurse, or nobody picked, still sees all three nurses.
- **Why:** Nurse 1 saw Nurse 2 and Nurse 3 as circles that looked like options to click, though they only lead back to Nurse 1's own screen.
- **Files:** `templates/index.html`, `evaluate.py` (new test: Nurse 1's box has no Nurse 2 or 3).

### 2026-12-29 · More made-up patients (20 extra, on/off)
- **What:**
  - `data/more_data.xlsx` holds **20 more made-up patients** (P011 to P030, Dec 1 to 7), with the same layout as the sample. `make_more_data.py` builds it, and a comment on each patient says what it is meant to show.
  - On **Try a check-in**, a button turns them on or off (`/more`). The setting is the file `data/more_on`, which is git-ignored. `rules.load_data()` reads the extra file only when it's on.
  - What the new patients cover:
    - 3 emergencies (P015 chest pain, P021 can't breathe, P027 fainted, with a pain alert in the same email)
    - pain on 2 days (P029)
    - pain and mood in one email (P018)
    - mood on 2 days (P023)
    - sleep two days in a row (P016)
    - pain exactly on the alert level (P024)
    - went quiet after Dec 4 (P019)
    - "blacked out", which is not on the emergency list, so it lands in "Check these too" (P020)
    - short sleep but not two days in a row, so no alert (P028)
    - missed days (P017) and blank answers (P022)
    - 8 patients who are fine
- **Result:** on, 30 patients and 20 emails for 16 patients. Off, the brief's 10 patients and **8 emails for 6 patients**, unchanged.
- **Why:** a busier ward makes the dashboard, the nurse queue and the "two nurses can't take the same patient" demo more convincing. Keeping it in a separate file means the brief's sample, which judges check, is never touched.
- **Files:** `make_more_data.py` (new), `data/more_data.xlsx` (new), `healthalerts/rules.py` (`MORE_XLSX`, `more_on`, `set_more`), `healthalerts/app.py` (`/more`), `templates/add.html`, `static/style.css`, `.gitignore`, `evaluate.py`, `README.md`
- **Tests:** 4 new tests. With extra patients on, there are 30 patients and 20 emails for 16 patients, and the 10 sample patients get exactly the same alerts as before. P027, P016 and P028 give the designed result. Turned off, it's 8 emails again. The tests always run on the sample only (`rules.MORE_ON` points to a temporary file).
- **Learn:** **don't change the official test data, add next to it.** The same rules run on both files, so the new patients also test the rules: each one was designed to give a known answer, and the tool's output matched every one.

### 2026-12-29 · Fixed: a patient finished before their email was sent stayed on the dashboard
- **What:**
  - A patient counts as **helped** once a nurse presses Done, if no new alert came in since (`_finished()` in `app.py`). Before, they also needed every alert email sent, so Patient 10 (emergency, Done, email never sent) stayed under "Emergency" while emailed patients moved to "Already helped".
  - Sending that email later no longer **reopens** the patient. `waiting.assign_alert()` sees that the visit already covered that check-in, and the email goes to the nurse who helped.
  - The patient page no longer offers "Accept" again for a finished patient. The "Email the nurses" count still includes helped patients' unsent alerts, so every alert still gets its one email.
- **Why:** nurses could take patients before pressing "Email the nurses", which the dashboard didn't expect.
- **Files:** `healthalerts/app.py`, `healthalerts/waiting.py`, `evaluate.py`
- **Tests:** nurses 78/78 (new: Done before the email puts the patient in Already helped; the late email doesn't reopen them).
- **Learn:** two separate facts ("was the email sent?" and "did a nurse finish?") were mixed into one question. Decide where a patient goes from the fact that matters to the nurse.

### 2026-12-29 · Summary types itself on the same page; nurses take patients from the dashboard
- **What:**
  - **"Write summary and send"** no longer jumps to the home page. The button turns into "Writing the summary" with a blinking cursor, then the summary types out letter by letter, followed by "Written by AI, passed all checks · Emailed to Nurse 1". `static/typing.js` sends the form with `fetch`, and `/send` answers with JSON when it sees the `X-Typing` header. Without JavaScript, the form still works and now comes back to the same page.
  - **After "Who are you?", a nurse lands on the main dashboard** ("Who needs help"), not a bare list. Patients are grouped by emergency, then 2 or more alerts, then 1 alert, each card with the circles and the reasons ("Alerts on 2 check-ins · Getting worse"), and a **Take Patient 7** button.
  - At the top: "You're free. Take the patient at the top first", or "You're with Patient 3" with a **Done** button. While busy, Take is greyed out.
  - Two nurses still can't take the same patient: the second gets "Too late: Nurse 1 already took Patient 7." The dashboard refreshes every 5 seconds.
  - "My screen" shows only the nurse's own patient, with a button back to the dashboard. The bare list there was removed.
- **Why:** the jump to the home page made it look like nothing happened. The bare list didn't show enough to choose a patient; the dashboard already does.
- **Files:** `healthalerts/app.py`, `static/typing.js` (new), `templates/base.html`, `index.html`, `nurse.html`, `patient.html`, `working.html`, `static/style.css`, `evaluate.py`
- **Tests:** nurses 76/76 (new: picking a nurse lands on the dashboard, Take on every card, the other nurse sees "Helping", and the taker sees "You're with" and Done).
- **Learn:** **progressive enhancement**: the form works on its own, and JavaScript makes it nicer. The typing is an animation of the finished, checked summary. The summary is never shown before the checker has passed it.

### 2026-12-29 · "Patient 5" and "Nurse 1" instead of P005 and N1
- **What:** every page and email shows friendly names. The data, rules, AI checker, links and forms still use the real codes. The patient page and the email also show the code once, to match the Excel file. "Try to fool the checker" keeps codes, because it shows the AI's real text.
- **How:** one function in `healthalerts/names.py` changes the words just before a page or email goes out. Write `{{ p.id }}` in templates as before. To show the real code on purpose, put it in `<code>`.
- **Files:** `healthalerts/names.py`, `app.py`, `mailer.py`, `templates/`, `static/style.css`, `evaluate.py`, `VIDEO_AND_NOTE.md`

### 2026-12-29 · Fixed: "N3 is busy" when all 3 nurses were busy, and the invisible "You are" name
- **What:**
  - The "Accept this patient" box on a patient page now says **"All 3 nurses are busy. P007 waits in line and goes to the first nurse who presses Done."** when nobody is free. Under it, every nurse's status in words: "N1: busy with P010 · N2: busy with P003 · N3: busy with P008".
  - A busy nurse sees "You're busy with P008. Press Done first."
  - The header's "You are N3" was dark text on the dark bar, so the name was invisible. It's now white.
- **Why:** after "Who are you?", a nurse saw only their own button, so N3 saw "N3 is busy" and couldn't tell that everyone was busy.
- **Files:** `templates/patient.html`, `healthalerts/app.py` (`helping` map for the patient page), `static/style.css`, `evaluate.py`
- **Tests:** nurses 72/72 (new: with all 3 nurses busy, the page says so and lists who each nurse is with).
- **Learn:** when you hide controls someone can't use, still **show the state** in words. Hiding the button removed the information too.

### 2026-12-29 · Two circles instead of a black line
- **What:** each alert is now drawn as the patient's usual number, an arrow, and the number that set off the alert, with the difference in words ("4 higher"). The dial with a black mark is gone.
- **Why:** nobody could tell what the black mark meant.
- **Files:** `templates/_gauge.html`, `index.html`, `patient.html`, `healthalerts/app.py`, `static/style.css`, `VIDEO_AND_NOTE.md`

### 2026-12-29 · Nurse screen: every patient, Take button, live for several nurses
- **What:**
  - After "Who are you?", the nurse's screen lists **every patient who needs a nurse** (the same patients as "Who needs help"), most urgent first, each with **Take P007**. Patients someone is with go to the bottom: "N1 is with them". While a nurse is with a patient, Take is greyed out until they press Done.
  - **Live:** nurse screens re-check every **2 seconds** (other pages stay at 5). `_live.html` reads the speed from `data-ms` on the page.
  - **Two nurses can't take the same patient.** `waiting.accept()` runs under one lock (`waiting.LOCK`) and refuses if someone is already with the patient. The second nurse sees "Too late: N1 already took P007." If a screen is up to 2 seconds old, the button may still show, but the server says no.
  - **Two computers:** `HOST=0.0.0.0 python run.py` lets laptops on the same Wi-Fi open it. The default is still localhost only. `threaded=True` handles several nurses at once.
- **Why:** nurses wanted to choose the patient themselves and see the whole list, and two nurses on two computers must never both take one patient.
- **Files:** `healthalerts/app.py` (`_everyone`, too-late message in `patient_accept`), `templates/nurse.html`, `templates/_live.html`, `static/style.css`, `run.py`, `evaluate.py`, `README.md`
- **Tests:** nurses 71/71. New tests: the list shows all 6 patients with Take; the second nurse gets "Too late" and the first keeps the patient; the other screen shows "N1 is with them"; and **three nurses pressing Take at the same moment (three threads)** gives exactly one nurse the patient.
- **Learn:** **never trust the screen, check on the server.** A page is always a little out of date, so the real decision happens at the moment of the click, inside a **lock**, which lets only one request change the saved state at a time. This is how a booking site stops two people buying the same seat. Live refresh is only for comfort; the lock is what makes it safe.

### 2026-12-29 · "Who are you?" page: nurses can't use each other's screens
- **What:**
  - A new page, `/who`, with four big buttons: **N1, N2, N3, Lead nurse**. The choice is saved in a browser cookie (`me`) for 12 hours, one shift.
  - **A nurse** opening another nurse's screen, or the nurse board, is sent back to their own screen, and can't press another nurse's buttons. Take, Done, Give to someone else and Accept all check `_not_you()`.
  - **The lead nurse** sees the board and can assign anyone.
  - With nobody picked, nurse pages send you to "Who are you?".
  - The header shows "You are N1 · Change". For a nurse, "Nurse board" in the menu becomes "My screen". On a patient page a nurse sees only "I'm N1"; the lead sees "Give to N1/N2/N3".
- **Why:** without sign-in, any nurse could open `/nurse/N2` and press N2's Done. The brief lets us skip sign-in, so this is the simplest fix that stops mistakes.
- **Honest limit:** anyone can pick another name on purpose. It prevents mistakes, not misuse. A real tool needs real sign-in.
- **Files:** `healthalerts/app.py` (`_me`, `_not_you`, `/who`), `templates/who.html` (new), `base.html`, `patient.html`, `static/style.css`, `evaluate.py`, `README.md`
- **Tests:** nurses 66/66. New tests cover a redirect when nobody is picked, N2 sent back from N1's screen and from the board, N2 unable to accept for N1 or press N1's Done, a nurse unable to assign from the board, and the lead able to assign.
- **Learn:** a **cookie** is a small value the browser sends back with every request, which lets the server remember a choice without a login. **Identifying** someone (who do you say you are?) is different from **authenticating** them (prove it). This page only identifies.

### 2026-12-29 · Plainer words on every page
- **What:** new tab names: Who needs help, Who is free, Try a check-in, Emails, and under More: Show the working, Try other rules, Can we trust the AI?. The send button says "Email the nurses". The pretend monitor is closed until you open it. Older entries below use the old names.
- **Why the button exists:** the 8 sample alerts are sent with one click so judges can watch. In real use emails would go out by themselves, as new check-ins already do.
- **Files:** all page templates, `healthalerts/app.py`, `VIDEO_AND_NOTE.md`, `README.md`

### 2026-12-29 · Nurse board simplified: Assign button, no Available/Occupied switch
- **What:**
  - **No switch.** A nurse is **busy only while helping a patient** and free again after **Done**. `waiting.load()` now works out "free" from the cases every time, so a nurse saved as "Occupied" by the old switch can't get stuck.
  - **Assign.** Every patient on the nurse board's waiting list has an **Assign** picker listing each nurse ("N1: free", "N2: busy with P008" greyed out, "N3: free, asked to see P003"). It reuses `waiting.accept()`. If that nurse had been asked to see someone else, that patient goes back in line.
  - **Give to someone else.** "I can't take this" became this button (`waiting.pass_on()`). The patient goes to the next free nurse, never back to the one who passed (`passed` list in the case). That nurse stays free for the next patient. `_fill()` now skips a patient nobody can take instead of stopping the whole line.
  - **Routes:** `/nurse/<n>/status` (the switch) was replaced by `/nurse/<n>/done` and `/nurse/<n>/pass`. The board's Assign uses `/patient/<id>/accept` with `next=/nurses`.
  - **Merge:** the team's fix that locked the switch while with a patient was merged in. Its intent ("only Done finishes a patient") is kept, and its tests were converted to the new buttons.
- **Why:** the switch didn't say what it did, three different buttons changed the same hidden state, and there was no way to assign a waiting patient. A nurse should understand every button at a glance.
- **Files:** `healthalerts/waiting.py`, `healthalerts/app.py`, `templates/nurses.html`, `nurse.html`, `patient.html`, `static/style.css`, `evaluate.py`, `README.md`
- **Tests:** nurses 60/60 (new: assign, busy refusal, give-to-someone-else never returns to the same nurse, old "Occupied" state cleared, old switch address gone).
- **Learn:** **derive state, don't store it twice.** "Busy" was a stored flag that could disagree with who the nurse was actually helping. Working it out from the cases means it can never be wrong. Also: a button label should say what happens ("Done with P008", "Assign"), not a state you have to interpret ("Available / Occupied").

### 2026-12-29 · Fixed: the Occupied switch finished the patient by accident
- **What:** while a nurse is with a patient, the switch is locked on "Occupied". Only **Done** finishes the patient. With no patient, the switch works as before.
- **Files:** `healthalerts/app.py`, `templates/nurse.html`, `nurses.html`, `patient.html`, `static/style.css`, `evaluate.py`
- **Learn:** one button should do one thing.

### 2026-12-29 · Accept button on every patient who needs someone
- **What:** the patient page has "Accept this patient" with a button for each nurse. It works before the emails are sent, and for "Please read these" patients. A busy nurse, or a patient someone is already helping, can't be picked. If the nurse had been asked to see someone else, that patient goes to the next free nurse.
- **Why:** the only button was on the nurse's own screen, and possible emergencies had none.
- **Files:** `healthalerts/waiting.py` (`accept`), `app.py`, `templates/patient.html`, `index.html`, `nurse.html`, `evaluate.py`

### 2026-12-29 · "Could be an emergency" is now red and hard to miss
- **What:** more worrying words, and a check-in that skips every question but has a message is always marked red, whatever the words are. It shows near the top of the first page and on the patient's page. Still no official alert and no email.
- **Why:** "im dead" with every question skipped was shown in orange with no quote, because "dead" was not on the list.
- **Learn:** a word list always misses something, so add a rule that does not depend on the words.

### 2026-12-29 · Built: "Please read these" for worrying words and skipped questions
- **What:** a check-in like "I think I'm dying" with no pain answer sets off no official alert, because the given rules have only three phrases. The first page now shows it near the top for a nurse to read. A skipped question in the newest check-in is shown too.
- **The alert rules did not change.** Still 8 emails for 6 patients, and these notes send no email.
- **Files:** `healthalerts/rules.py` (`find_look_words`, `to_read`), `config.json` (`look_words`), `app.py`, `templates/index.html`, `evaluate.py`
- **Learn:** a missing answer is not a zero. Say it is missing.

### 2026-12-29 · Fixed: emails kept using the template after a key was added
- **What:** summaries written without a key were saved and reused, so the page said AI was on but emails still used the template. Now only AI summaries are saved. A test covers it. The tool also asks for up to four summaries at once, so sending is faster.
- **Files:** `healthalerts/ai.py`, `app.py`, `evaluate.py`
- **Learn:** a page saying "AI on" is not proof. Check who wrote the email.

### 2026-12-29 · Every page split into named parts
- **What:** each page now has titled parts with one short line on what they show. On the first page the ring says "6 of 10 patients need a nurse", and the cards sit in coloured groups: emergency words, more than 1 alert, 1 alert, with a nurse now.
- **Why:** a number with no label means nothing to someone new.
- **Files:** all page templates, `static/style.css`, `healthalerts/app.py`

### 2026-12-29 · Pull conflict fixed (GitHub Desktop: "Unable to pull when changes are present")
- **What:** local, uncommitted edits to `DOCUMENTATION.md` and `data/eval_results.json` clashed with 3 new team commits. Kept the team's `eval_results.json` (their fresh AI run, 8/8 first try), put the local change-log entries aside with `git stash`, pulled, then merged both sets of entries by hand.
- **Files:** `DOCUMENTATION.md`
- **Learn:** git won't pull over uncommitted changes to the same files. Fix it by committing or stashing first, then pulling. If both sides edited the same lines, git marks a conflict with marker lines, and you keep the parts you want and delete the markers.

### 2026-12-29 · AI turned on and checked end to end
- **What:**
  - Added the Anthropic API key to `.env`. It's git-ignored and the file is readable only by you (`chmod 600`).
  - Cleared the old template summaries (`data/summary_cache.json`) and the inbox, restarted the app and sent all alerts again.
  - Reran `python evaluate.py` with AI on.
- **Result:**
  - **8 of 8 emails** have real AI summaries ("Written by AI, passed all checks") and the disclaimer.
  - Test set: rules 21/21, checker 15/15, nurses 32/32, **checker attack caught 748/748**, AI first try 8/8.
- **Why:** the emails said "AI summary unavailable… plain template used" because there was no key. Quality of AI use is 25% of the score.
- **Files:** `.env` (local only, never committed). The new test results were replaced by the team's identical fresh run (see the entry above)
- **Learn:**
  - The app reads `.env` once at start (`load_dotenv()` in `run.py`), so it must be **restarted** after adding a key.
  - When the AI was off, template summaries were cached, so the cache had to be cleared to get fresh AI summaries.
  - Never commit keys. `.gitignore` keeps `.env` out of git.

### 2026-12-29 · Test inbox running (fixed "Could not reach the test inbox")
- **What:** "Send all alerts" failed with `[Errno 61]` (connection refused) because Mailpit wasn't running. Started it in Docker:
  `docker run -d --name mailpit --restart unless-stopped -p 8025:8025 -p 1025:1025 axllent/mailpit`.
  Then sent all alerts: **8 emails arrived** in the inbox at http://localhost:8025.
- **Why:** step 4 of the video needs the alert emails in a test inbox.
- **Files:** none (local setup only).
- **Learn:** `Errno 61` means nothing is listening on that port: the app tried SMTP on `127.0.0.1:1025` and no server answered. Mailpit opens **1025** (SMTP, where the app sends) and **8025** (the web inbox you look at). `--restart unless-stopped` brings it back after a reboot, as long as Docker is running. To start it by hand later: `docker start mailpit`.

### 2026-12-29 · Clearer tab names
- **What:** "Patients" is now "Who needs help", "New check-in" is now "Test a check-in", and the header says "For the care team".
- **Why:** the old names made it look like patients use this tool. They don't. Only the care team does, and it has no login because the brief says sign-in can be skipped.
- **Files:** `templates/base.html`, `add.html`, `patient.html`, `static/style.css`, `VIDEO_AND_NOTE.md`, `README.md`

### 2026-12-29 · Every tab uses circles and fewer words
- **What:** Nurses, the nurse screen, New check-in, Test alert levels, AI quality, the patient page and "How it was worked out" now match the first page. Mood and pain are picked by tapping a circle, and "No answer" is its own choice. Alert levels are sliders. Long tables are closed until you open them. Nothing was removed.
- **Not required by the brief:** the patient's side. It is on the brief's "What you can skip" list. New check-in is there to show the tricky cases.
- **Files:** `templates/_gauge.html` (shared pictures), the other templates, `static/style.css`, `healthalerts/app.py`
- **Learn:** draw a picture once and share it, so every page explains itself the same way.

### 2026-12-29 · Built: calm dashboard with less to read
- **What:** the first page is now one ring (how many patients need a nurse), the nurses as circles, one button and one card per patient, most urgent first. Every card uses the same picture: a round gauge that starts at the patient's usual, with a black mark at the top for the alert line. Reasons and summaries are on the patient's page. This also builds the "on the line" idea. Colour only means how urgent: red for emergency words, amber for more than one alert, blue for one. Each colour also has a label.
- **The old tables moved** to `/working` ("How it was worked out", under More). Nothing was removed. Reset demo is at the bottom of that page.
- **Nurse screens** no longer show the menu.
- **Why:** tired nurses should not have to search. A [review of clinical dashboards](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6002673/) reported lower mental load and fewer errors. In a [simulation with ICU nurses](https://repository.arizona.edu/handle/10150/679151), a better organised record screen cut task time and workload. Neither tested our tool.
- **The alert rules did not change.**
- **Files:** `templates/index.html`, `working.html`, `base.html`, `static/style.css`, `healthalerts/app.py`, `snapshot.py`, `evaluate.py`
- **Learn:** make every card answer the same question in the same place, so the reader learns it once.

### 2026-12-29 · Design plan published on the GitHub Pages site
- **What:** `snapshot.py` now also copies `design-plan.html` into `docs/`. Rebuilt the site and pushed, so the plan is at `https://redhasanh1.github.io/health-alerts/design-plan.html`. The dashboard pages were already up to date.
- **Why:** the team wanted everything on the GitHub link. The site only serves `docs/`, and `snapshot.py` wipes `docs/` on every run, so a hand-copied file would vanish on the next rebuild.
- **Files:** `snapshot.py`, `docs/design-plan.html`
- **Note:** the five standout ideas and the research ideas are **planned, not built**, so the dashboard has no new features from them yet.
- **Learn:** GitHub Pages serves a static folder (here `docs/`). When a script generates that folder, add new files **in the script**, not by hand, or they get deleted the next time it runs.
### 2026-12-29 · Built: checker box, checker attack, pretend monitor, went quiet, blind spots
- **What:**
  - `/fool`: type a false summary and see the checker block it.
  - **Checker attack** in `evaluate.py`: `broken_copies()` breaks 16 true summaries in 748 ways. The first run let **7** through, such as "mood was 4, down 2 from the usual 4". `check_summary()` now needs today's number in its own right, and checks the number given for the earlier sleep check-in. It catches 748 of 748.
  - `healthalerts/monitor.py`: made-up heart rate, blood pressure and oxygen on each patient page. It only changes the order of the waiting list. It never sets off an alert.
  - **Went quiet** (`quiet_days` in `config.json`) and **blind spots** (`rules.blind_spots`) on the dashboard.
  - `evaluate.py` now ignores check-ins added during a demo.
- **The alert rules did not change.** Still 8 emails for 6 patients.
- **Research used:**
  - Trends in vital signs found worsening patients better than single values, though the evidence is low certainty ([systematic review](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6333367/)). So the monitor compares averages.
  - In a heart failure trial, a week with fewer readings sent was linked to more hospital stays or deaths the next week ([BEAT-HF analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC7352152)). This shows a link, not a cause. So going quiet counts.
- **Files:** `healthalerts/monitor.py`, `ai.py`, `app.py`, `rules.py`, `waiting.py`, `templates/fool.html`, `patient.html`, `index.html`, `nurse.html`, `quality.html`, `evaluate.py`, `snapshot.py`, `README.md`
- **Learn:** passing 15 hand-written tests felt safe, but attacking the checker found 7 holes in one run. Let code invent the bad cases, because people only test the mistakes they think of.

### 2026-12-29 · Built: waiting list, nurse screens and one-nurse emails
- **What:** new `healthalerts/waiting.py` decides who is seen first and which nurse gets the email. New pages: `/nurses` (lead nurse) and `/nurse/N1` (one patient, one button). The email is redesigned: what happened in large type, one button, then the AI summary and rule results. Subjects carry the numbers. A new check-in that alerts is emailed by itself.
- **The alert rules did not change.** Still 8 emails for 6 patients.
- **Why:** less to think about for a tired nurse, and one named person for every alert.
- **Research used:** a review of 17 dashboard studies linked dashboards to lower mental load and advises removing extra information ([JMIR Human Factors 2018](https://humanfactors.jmir.org/2018/2/e22)). Alarm guidance says to plan what happens when a nurse can't accept an alarm ([AAMI 2017](https://www.aami.org/docs/default-source/foundation/alarms/bit/2017horizons_secondary_notification.pdf)), so we added "I can't take this" and the lead nurse.
- **State:** `data/nurses.json` (git-ignored). "Reset demo" clears it. If an email can't be sent, the assignment is undone.
- **Settings:** `nurses`, `raise_after_min`, `overdue_min`, `overdue_emergency_min` in `config.json`. The minutes are our own choices, not medical rules.
- **Files:** `healthalerts/waiting.py`, `app.py`, `mailer.py`, `rules.py` (default settings only), `templates/nurse.html`, `nurses.html`, `_live.html`, `static/style.css`, `evaluate.py` (16 new tests), `README.md`, `design-plan.html`
- **Learn:** sort by a **tuple** (step, overdue, trend, wait) instead of one mixed score. Python compares the first item, then the next, so every position can be explained in words.

### 2026-12-29 · "Five ideas most teams won't think of" added to the design plan
- **What:** added a new section to the Plan tab of `design-plan.html`, before "One nurse for every alert". It has a callout and five "Standout" idea cards. The callout says **4 of the 9 alerts sit exactly on the alert level**: P005 mood on Dec 5 and Dec 6, P007 pain, P009 mood. The cards:
  1. The AI never types a number
  2. Attack our own checker ("caught N of N")
  3. Play the week
  4. "On the line" badge
  5. Blind reader check
  
  **No features were built.** The team will pick.
- **Why:** to find ideas that make our tool provably better than "rules decide, AI writes", which every team will build.
- **How the callout was found:** ran `rules.run_all()` and computed each alert's margin = |change| − alert level.
- **Files:** `design-plan.html`
- **Learn:**
  - **Correct by construction:** design the system so a mistake can't happen (the AI writes slots, code fills the numbers), instead of catching the mistake afterwards.
  - **Mutation testing:** deliberately break good outputs in many small ways and check that your tests catch every break. The catch rate measures how strong your tests are.
  - **Boundary cases:** "3 or more" vs "more than 3" is the classic off-by-one bug, and the sample data has 4 alerts that test it.

### 2026-12-29 · Nurse toggle and one-nurse emails added to the design plan
- **What:** the nurse checkbox became a toggle on the webpage: Available, or Occupied with a patient ID. Both tabs have a working mock-up beside the email it leads to. Each alert email goes to one available nurse only, or to the lead nurse if nobody is available. **Nothing is built in the tool yet.**
- **Why:** an email can't change after it is sent, so availability has to live on the webpage. One recipient makes one person responsible.
- **Rule kept:** still one email per check-in. An alert that was already sent stays with its nurse.
- **Files:** `design-plan.html`, `DOCUMENTATION.md`
- **Learn:** put things that change (status) in the app, and use email only to tell someone what happened.

### 2026-12-29 · Design plan cut to six jobs, nurse assignment added
- **What:** the 21 "To add" items became six jobs: new dashboard look, better emails, assign a nurse, try to fool the checker, show the working, blind spot finder. Two more are "only if there is time". Seven moved to "What comes next": workload preview, flag patients who go quiet, engagement panel, inbox threading, alerts as JSON, apply levels with one click, mark as seen.
- **New:** a "One nurse for every alert" section with a working mock-up. A checkbox marks each nurse as available, or busy handling a patient.
- **No features were built.** Only the plan changed.
- **Why:** 21 items is too many before the feature freeze. Naming one nurse per alert makes someone responsible for it.
- **Files:** `design-plan.html`, `DOCUMENTATION.md`
- **Learn:** check a rule against the scale it uses. P006's usual pain is 7.3, so an alert needs 10.3, but pain stops at 10. That alert can never happen.

### 2026-12-29 · Research on company value, and new ideas added to the design plan
- **What:** pulled the teammate's latest `design-plan.html` (adds the Design tab), then added to its Plan tab:
  - a "Research" section: "Everyone can build with Claude. Here's why they'd pick ours", with 6 reasons
  - 6 new idea cards marked **New**, under "What still needs adding": show the working, inbox threading, workload preview, engagement panel, run stats line, alerts as JSON. Each card has a "Stays inside the rules" line
  - a longer "Leave out" list
  - a Sources list
  
  **No features were built.** The team will choose what to keep.
- **Why:** the question was why a care company would pick our tool when anyone can build with Claude. The answer: the value isn't the AI text, it's the guardrails around it (fewer emails, alerts that can be checked, AI proven by tests, low cost).
- **Research used:**
  - Digital alert fatigue is common in remote care and linked to fewer escalations (BMC Nursing 2026).
  - Strict thresholds increase workload (JMIR Med Inform 2025).
  - FDA decision-support guidance asks that a professional can independently review the basis for what software shows.
  - Medicare remote therapeutic monitoring counts days of self-reported data (16+ days per 30, plus 2 to 15 day codes from 2026).
  
  Links are in the page's Sources section.
- **Files:** `design-plan.html`
- **Learn:** when everyone has the same AI, the edge is in **trust and workflow**: proving the output is right, reducing work for the user, and keeping costs predictable. Ground product claims in research, and write down the limits too (we make no regulatory or billing claims).

### 2026-12-29 · Plan and documentation brought into `main`; docs updated for the team's changes
- **What:** copied the docs commit onto `main` with `git cherry-pick`. Then updated this file for two team commits already on `main`:
  - `29c1aee` "Stricter summary checker, safer new check-ins, Windows steps"
  - `a29512e` "Update the public site and make the snapshot work on any computer"
- **Sections updated:** 6.4 (emergency matching), 6.6b (new-check-in checks), 8.2 to 8.5 (prompt, checker, cache), 9 (SMTP host), 10 (`/add`, `/levels`), 11 (test totals), 4 (snapshot).
- **Why:** the user asked for the plan and documentation on `main`, and the documentation must stay true to the code.
- **Note:** local `main` and `origin/main` have the **same files but different commit hashes**: the team's commits were rewritten with different authors on GitHub. Before pushing, the team must agree on one history, otherwise `git push` is rejected.
- **Learn:** `git cherry-pick <commit>` copies one commit onto the current branch as a new commit. It's useful when a fast-forward merge isn't possible because the branches have moved apart. Two commits with the same files but different authors or parents get different hashes, because the hash covers all of that information.

### 2026-12-29 · Committed the plan and the documentation
- **What:** committed `PLAN.md` and `DOCUMENTATION.md` on a separate branch (`docs/plan-and-documentation`). `CLAUDE.md` was left uncommitted.
- **Why:** to keep the plan and the learning guide safe in git history.
- **Files:** `PLAN.md`, `DOCUMENTATION.md`
- **Note:** the commit uses the local git identity (real name and email), by choice. This must be fixed before the repo goes public (see the open compliance issue in `PLAN.md` section 3).
- **Learn:** a commit records the author's name and email from `git config user.name` and `user.email`. You can see them with `git log --format='%an <%ae>'`.

### 2026-12-29 · Learning documentation and the "document every change" rule
- **What:** created this `DOCUMENTATION.md`, added `CLAUDE.md` so every future change gets logged here, and saved the same rule to the assistant's memory.
- **Why:** the team wants to learn everything about the project: logic, design, architecture, and every change.
- **Files:** `DOCUMENTATION.md`, `CLAUDE.md`
- **Learn:** good documentation explains *why*, not just *what*. Keeping a change log next to the code means the history is easy to read without digging through git.

### 2026-12-29 · Build plan (`PLAN.md`)
- **What:** wrote a full plan: scoring map, compliance checklist, build phases 0 to 4 with acceptance checks, video script, submission note, timeline, risks, finalist prep.
- **Why:** to finish strongly before the deadline (12:00 p.m. ET, Dec 30) without breaking what works.
- **Files:** `PLAN.md`
- **Learn:** plan around the **scoring criteria**; the brief says extras only score if they make the tool more useful, handle a tricky case, or show the AI works well.

### 2026-12-29 · Compliance audit (no code changed)
- **What:** checked every rule in the brief. Re-calculated all alerts with a separate script → same 8 emails for 6 patients. Confirmed the disclaimer is in the tool and the emails, emails go only to the test inbox, there are no secrets in the git history, and there's no licence file.
- **Found:** commit `394d021` has a real name and email as author (against "leave your name out of everything"), and the repo is on another account. Fix pending a decision.
- **Learn:** verify with an **independent** method, not the code's own tests. Git history is public too, so author names and emails count.

### 2026-12-29 · Local setup
- **What:** the macOS system Python (3.9) was too old for `anthropic>=2.0`, so we created `.venv` with Python 3.12 using `uv`, installed the requirements, and ran the app at http://localhost:5050.
- **Files:** `.venv/` (git-ignored)
- **Learn:** read the error, then check the version requirements; `uv` can download the right Python version for you.

### Before 2026-12-29 · Original build (from git history)
- `121e104` start project → `2fa36ae` brief and data → `7b6a88f` rules engine, AI summaries with checks, dashboard, test emails, test set → `0c7bb36` `ant` sign-in detection, AI test results, video plan → `91126b8` GitHub Pages snapshot → `0f5e170` README link → `394d021` added `project-5/` copies of the brief and data.

---

## 14. Glossary

| Term | Meaning |
|---|---|
| Baseline | Same as usual level |
| Threshold | Same as alert level |
| Flask | A small Python web framework: maps URLs to functions |
| Jinja2 | The template language Flask uses to fill HTML with data |
| Route | A URL path the app answers, e.g. `/patient/P005` |
| SMTP | The protocol for sending email; Mailpit listens on port 1025 |
| openpyxl | Python library that reads Excel files |
| dataclass | A Python class that mainly holds data (`CheckIn`, `Alert`, `Result`) |
| Regex | A text pattern, used to find numbers and banned words |
| Cache | Saved results so the same work isn't repeated |
| Hash (sha256) | A fingerprint of data; same facts → same key |
| venv | An isolated Python install for one project |
| `.env` | A file of secrets loaded at start; never committed |
| Context processor | A Flask hook that adds values to every template |
| SVG | Vector image format written as text; used for the charts |

---

## 15. Lessons learned

1. **Let rules decide and AI describe.** Things that must be exact and testable belong in code.
2. **Never trust AI output without checking it.** Compare every number against the facts, and block advice words.
3. **Blank is not zero.** Treating a missing answer as 0 would create false alerts and false averages.
4. **Define "in a row" carefully.** By check-ins, not calendar days, so missed days don't break streaks.
5. **Floating point needs a tolerance** when comparing with a threshold (`1e-9`).
6. **Have a fallback for everything:** AI down → template; Mailpit down → clear error message.
7. **Keep settings out of code** (`config.json`) so non-programmers can change them.
8. **Verify independently.** Our test expectations were written by hand before the code ran.
9. **Privacy includes git history.** Author names and emails become public when a repo goes public.
