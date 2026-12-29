# Health Alerts: complete build plan

> **Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.**

This plan takes the current tool to a finished, winning entry for Patry AI Hackathon Project 5 (Mindstride). It **builds on the code that already works** instead of rewriting it. The rules engine already gives the correct result (8 alert emails for 6 patients, checked independently against the data file), and a rewrite this close to the deadline would only add risk.

---

## 1. Goal and deadline

**Challenge (from the brief):** build a tool that reads daily check-ins and emails a short alert when a patient gets worse. Our rules decide who gets an alert, and AI writes what changed.

**Who it's for:** a nurse or another care team member, who gets the alert by email.

| What | Detail |
|---|---|
| Deadline | **12:00 p.m. ET, Wednesday Dec 30, 2026.** Late entries aren't accepted |
| Hand in | 1. Video link (1 to 3 min, camera off, account name doesn't show who you are) 2. Public GitHub repo on your own account 3. Note of up to one page, typed into the form |
| Freeze | After the deadline, don't change the repo or the video, or the entry won't count |
| Finalist call | Thu Dec 31, 10 min online: run the tool and make one small change (for example a different alert level) |
| If you win | Make the repo private once results are out (allowed) |

---

## 2. Scoring map (each criterion is 25%)

The brief says an extra feature on its own adds no marks. It only scores if it makes the tool **more useful**, handles a **tricky case**, or **shows how well the AI works**. Every task below is tied to one of those.

| Criterion | What judges look for | How we earn it | Video moment |
|---|---|---|---|
| **Usefulness** | Right patients get an alert, and a nurse could act on it quickly | Correct rules (done). Urgent-first list (done). Subject lines a nurse can triage from (Phase 1). "No check-in" flag (Phase 1). What happened after the alert (Phase 1) | Steps 3 and 4 |
| **Working demo** | All four video steps shown working | All four steps work today. Phase 0 makes sure AI and Mailpit are live while recording | Steps 1 to 4 |
| **Quality of AI use** | Summaries are clear and match the numbers, and you or the tool check them | `check_summary` with retry and fallback (done). Test set (done). Check badge in the email (Phase 1). Live checker demo (Phase 3) | Step 4 and the best extra |
| **Clarity** | Someone new can follow what you built and how it works | "How it works" strip (Phase 4). README. Tight video script (section 7) | Whole video |

**Top marks also need something tricky shown**, such as a new check-in with an emergency word or a missing answer. That already works through the "New check-in" presets, and Phase 2 adds more.

---

## 3. Compliance checklist

| Rule (brief) | How it's met | Where | Status |
|---|---|---|---|
| Use the rules from the first tab and the Alerts tab | Usual level = average of first 3 check-ins; pain +3, mood −2, sleep −2.5 h two check-ins in a row, emergency words on any day | `config.json`, `healthalerts/rules.py` (`baseline`, `evaluate_patient`) | ✅ Checked by an independent recalculation |
| Blank answer: leave it out, don't count it as 0 | Blank values become `None` and are listed | `rules.load_data`, `rules._num` | ✅ |
| Missed day: skip it. "Two in a row" means the last two done | Sleep streak goes by check-ins, not calendar days | `rules.evaluate_patient` | ✅ (P008) |
| One email per check-in; two alerts go in one email | One `Result` per check-in, all alerts listed | `mailer.build` | ✅ |
| Test inbox only | SMTP to `localhost:1025` (Mailpit), addressed to `care-team@test.local` | `healthalerts/mailer.py` | ✅ |
| Summaries can't diagnose or suggest treatment | Banned-word check, retry, then template fallback | `ai.check_summary`, `ai.BANNED` | ✅ All 8 real summaries are clean |
| Disclaimer in the tool and the email | Shown on every page, and at the top and bottom of every email | `ai.DISCLAIMER`, `templates/base.html`, `mailer.build` | ✅ |
| Made-up patients only | Only the given Excel file plus made-up added check-ins | `data/sample_data.xlsx`, `data/extra_checkins.json` | ✅ |
| Results come from the tool, not by hand | Everything is calculated. Only the test set's expected answers are hand-written | `rules.run_all`, `evaluate.py` | ✅ |
| No passwords, keys or personal info, including old versions | `.env` is git-ignored; the history has no keys | `.gitignore` | ⚠️ **See below** |
| No open-source licence | No licence file | — | ✅ |
| Leave name, school and employer out of everything | No names in files | — | ⚠️ **See below** |
| Repo on your own account | — | — | ⚠️ **See below** |

### ⚠️ Open compliance issues (fix in Phase 0)
1. **Commit `394d021` ("Data and Breif File") is pushed with a real name and email as author.** Fix it with one of these:
   - **(a)** Rewrite the author to an anonymous name and a `users.noreply.github.com` email, then force-push.
   - **(b)** Start a fresh repo under an anonymous account and push a clean history.
2. **The repo is on another account (`redhasanh1`).** Confirm it's yours or a teammate's (if teams are allowed). Otherwise move it to your own anonymous account (option b above).
3. Check the YouTube channel name and the Mailpit and dashboard screens in the video for anything personal, such as the browser profile name or bookmarks.

---

## 4. Current state

### Must-haves (the four video steps)
| Step | Where it is | Status |
|---|---|---|
| 1. Tool loading the check-ins | Dashboard section 1: 69 check-ins, tabs read, blank answers and missed days listed | ✅ |
| 2. One patient's usual level, and what changed | `/patient/<id>`: week table with changes, 3 charts with usual-level and alert-level lines | ✅ |
| 3. Who gets an alert and who doesn't, all ten | Dashboard "All patients" table with the biggest change for those without an alert | ✅ |
| 4. Alert email in the test inbox, summary matches the numbers | "Send all alerts to test inbox", email with the AI summary and the rule results under it | ✅ (needs Mailpit and an API key running) |

### The brief's "go above and beyond" ideas
| Idea | Status |
|---|---|
| One-page view of a patient's week | ✅ `/patient/<id>` |
| A list with the most urgent patients first | ✅ `rules.urgency` |
| A list of slow changes the rules miss | ✅ `rules.watchlist` (P004 pain +2 for 3 days) |
| A way to test different alert levels | ✅ `/levels` |
| Extra: add a made-up check-in | ✅ `/add` with tricky presets |
| Extra: AI quality page and test set | ✅ `/quality`, `evaluate.py` (19/19 rules, 8/8 checker) |

### Known gaps (from the README and my review)
- Misspelled emergency words ("fanted", "cant breath") are not caught.
- ~~New check-ins are not validated~~: done by the team in `29c1aee` (`rules.entry_problems`). Phase 2.2 is complete.
- The email subject doesn't show the numbers, so a nurse has to open each email.
- A patient who stops checking in is never flagged.
- Changing alert levels for real means editing `config.json` by hand. The `/levels` page only previews.

---

## 5. Architecture

```
data/sample_data.xlsx  (+ data/extra_checkins.json for added check-ins)
        │
        ▼
rules.load_data()      → patients, check-ins, problems (blank answers)
        │
        ▼
rules.run_all(cfg)     → baseline() → evaluate_patient() → alerts per check-in
        │                 watchlist() (slow changes), urgency() (sort order)
        ▼
ai.facts_for()         → the only facts the AI may use (numbers, words, blanks)
        │
        ▼
ai.summarize()         → Claude writes the summary → ai.check_summary()
        │                 fails → one retry with the problems listed → fails → ai.template_summary()
        ▼
mailer.build()/send()  → email (disclaimer, summary, check result, rule results) → Mailpit :1025
        │
        ▼
app.py (Flask, :5050)  → dashboard, patient page, /add, /levels, /quality
```

| File | Job |
|---|---|
| `healthalerts/rules.py` | Load data, usual levels, alert rules, slow changes, urgency |
| `healthalerts/ai.py` | Build facts, Claude prompt, summary checker, template fallback, cache |
| `healthalerts/mailer.py` | Build and send the email to Mailpit |
| `healthalerts/app.py` | Flask routes and SVG charts |
| `templates/*.html`, `static/style.css` | Pages |
| `config.json` | Alert levels and emergency words (**the one place to change a level**) |
| `evaluate.py` | Test set; writes `data/eval_results.json` for the AI quality page |
| `snapshot.py` | Builds the read-only GitHub Pages copy in `docs/` |

**Rule for new work:** add to these functions, don't build parallel code paths. Every new rule-like behaviour gets a case in `evaluate.py`.

---

## 6. Build phases

Each task lists the files to change and an acceptance check. Do the phases in order. **Phases 0 and 1 alone are a strong entry**; the rest are a bonus.

### Phase 0: setup and compliance (MUST, about 1 h)
| # | Task | Files | Done when |
|---|---|---|---|
| 0.1 | Python 3.10+ venv: `uv venv --python 3.12 .venv && uv pip install -r requirements.txt` | — | `python run.py` serves :5050 |
| 0.2 | Install and start Mailpit (download the binary from GitHub releases, or use Docker) | — | http://localhost:8025 opens |
| 0.3 | Add `ANTHROPIC_API_KEY` to `.env` (never commit it) | `.env` | Dashboard shows "AI on" |
| 0.4 | Fix the identity and account issues (section 3) | git history | `git log --all --format='%an %ae'` shows no real name or email |
| 0.5 | Remove the duplicate `project-5/` folder (same files as `brief/`) | repo | Only `brief/` remains |
| 0.6 | Run `python evaluate.py` with AI on | `data/eval_results.json` | 19/19, 8/8, AI summaries pass |
| 0.7 | `git tag v-demo-safe` | — | A safe point to roll back to |

### Phase 1: usefulness for a nurse (HIGH, about 3 h)
| # | Task | Files | Done when |
|---|---|---|---|
| 1.1 | **Subject lines a nurse can triage from:** `URGENT · P010 · Emergency: "fainted" · Dec 2` and `P005 · Mood −2, Sleep −2.8 h (2 in a row) · Dec 5` | `mailer.build` | The inbox list alone shows who and what |
| 1.2 | **Check badge in the email:** "✓ Checked: 5 of 5 numbers match the rule results · every alert named · no diagnosis or advice words" (counts taken from `check_summary`) | `mailer.build`, `ai.summarize` (return the count of numbers checked) | The badge shows on every email |
| 1.3 | **Link to the patient page** in the email (`http://localhost:5050/patient/P005`) | `mailer.build` | Clicking it opens the week view |
| 1.4 | **"No check-in for 2+ days" flag** on the dashboard (not emailed; the rules don't cover it), using each patient's last check-in date compared with the last date in the data | `rules.run_all` (new field), `templates/index.html` | A test patient with no recent check-ins shows the flag |
| 1.5 | **What happened after the alert** on the patient page and in the dashboard row: "Next check-in Dec 7: mood 3 (back toward usual)" | `templates/patient.html`, `templates/index.html` | Shown for P005 |

### Phase 2: tricky cases (HIGH, about 2 h)
| # | Task | Files | Done when |
|---|---|---|---|
| 2.1 | **Emergency-word variants and misspellings:** add `"emergency_variants"` to `config.json` (e.g. "chest pains", "cant breath", "can not breathe", "fanted"). Only add variants of the three listed phrases, so the brief's rule stays the same. Add a small edit-distance match (distance ≤ 1 on words of 5+ letters) in `rules.find_emergency`. Flag fuzzy hits "please read it", the same way negations are flagged now | `config.json`, `rules.find_emergency`, `rules._norm` | "fanted" and "cant breath" alert and are flagged; "fine" does not alert |
| 2.2 | **Validate new check-ins:** mood 1 to 5, pain 0 to 10, sleep 0 to 24, date not already used by that patient, at least one answer or symptom. Show a clear error message | `app.add`, `templates/add.html` | Pain 15 is rejected with a message |
| 2.3 | **More presets:** misspelled emergency word, all answers blank, a check-in exactly at the alert level | `app.add` presets | Each works with one click |
| 2.4 | **Test cases** for all of the above | `evaluate.py` | All pass, and the quality page shows them |

### Phase 3: AI quality you can see (MEDIUM, about 2 h)
| # | Task | Files | Done when |
|---|---|---|---|
| 3.1 | **Live checker demo** on `/quality`: pick a planted bad summary (wrong number, "could indicate a clot", missing alert) or type one, then see the list of problems `check_summary` finds | `app.py` (new POST route), `templates/quality.html` | Typing "pain 9" for P003 shows "number 9 is not in the facts" |
| 3.2 | **Numbers traced to facts:** in the dashboard summary, wrap each number in a highlight with a tooltip naming its fact ("usual pain level") | `ai.py` helper, `templates/index.html` | Hovering shows the source |
| 3.3 | **Pass-rate line** on the dashboard: "8 of 8 AI summaries passed the checks first time (0 retries, 0 template)" | `app.index`, `templates/index.html` | Matches `eval_results.json` |

### Phase 4: clarity and finalist readiness (MEDIUM, about 1 h)
| # | Task | Files | Done when |
|---|---|---|---|
| 4.1 | **"How it works" strip** at the top of the dashboard: Check-ins → Rules decide → AI writes, code checks → Email to test inbox | `templates/index.html`, `static/style.css` | Readable in 5 seconds |
| 4.2 | **"Apply these levels" button** on `/levels` that writes `config.json` (plus a "Restore defaults" button) | `app.levels` (POST), `rules.load_config`, `templates/levels.html` | The finalist-call change takes one click |
| 4.3 | Update the README: new features, updated "What doesn't work yet" | `README.md` | Matches the tool |
| 4.4 | Rebuild the snapshot: `python snapshot.py` | `docs/` | The Pages site shows the new features |

### Out of scope (the brief says these can be skipped)
Sign-in, the patient side, running on a schedule or non-stop, real email addresses, medical records. A full rewrite in another framework is also out: it scores nothing and risks the deadline.

---

## 7. Video script (aim for 2:45, nothing after 3:00 is scored)

**Before recording:** AI on (header says so) · Mailpit running and inbox emptied · click "Reset demo" · browser with a clean profile, no bookmarks bar · camera off · zoom the browser to 125% so numbers are readable.

| Time | Show | Say (short) |
|---|---|---|
| 0:00–0:15 | Dashboard, "How it works" strip | "Rules decide who gets an alert. AI writes what changed. Code checks every summary before it's sent." |
| 0:15–0:35 | Section 1 | "It loads 69 check-ins from the Excel file. Blank answers are left out, not counted as 0. P008's missed day is skipped." |
| 0:35–1:00 | P005 page | "Usual level is the average of the first three: mood 4, sleep 7.3 hours. On Dec 5 mood fell to 2 and sleep was 4.5 hours two check-ins in a row, so both alerts go in one email." |
| 1:00–1:20 | All-patients table | "Six of ten patients get an alert, eight emails. P001, P002, P004 and P006 don't, and here's their biggest change, under the level." |
| 1:20–1:50 | Send all → Mailpit inbox → P005 email | "The subject alone tells the nurse what changed. The AI summary matches the rule results below it, and the badge shows every number was checked." |
| 1:50–2:20 | Tricky case: New check-in, "Chest pain, missing pain answer" (or the misspelled word) | "A new check-in with an emergency phrase and no pain answer goes straight to the top as urgent, and the email says pain wasn't given." |
| 2:20–2:45 | Best extra: live checker demo, then a glance at Test alert levels | "If the AI makes up a number or guesses a diagnosis, the checker blocks it. Here I type a wrong number and it's caught. And any alert level can be tested before it's changed." |

---

## 8. Submission note (paste into the form, under one page)

> **How to start it:** Install Mailpit and start it (test inbox at http://localhost:8025). With Python 3.10+: `python3 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`, then `python run.py` and open http://localhost:5050. For AI summaries put `ANTHROPIC_API_KEY` in a `.env` file (copy `.env.example`). Without it the tool still runs with template summaries, and it says so. Alert levels are in `config.json` or on the "Test alert levels" page. Run `python evaluate.py` for the test set. Full steps are in the README.
>
> **AI tools and ready-made code:** Claude (Anthropic API) writes the alert summaries; code checks every summary (numbers, alerts named, blank answers, no diagnosis or advice words) before it is sent, with one retry and a template fallback. An AI coding assistant (Claude) helped write the code. Open source: Python, Flask, openpyxl, python-dotenv, anthropic SDK, Mailpit.

---

## 9. Timeline to the deadline (all times ET)

| When | What |
|---|---|
| Dec 29, evening | Phase 0 (setup, identity fix, tag `v-demo-safe`) |
| Dec 29, late evening | Phase 1 |
| Dec 30, early morning | Phase 2, then Phase 3/4 if there's time |
| **Dec 30, 9:00 a.m.** | **Feature freeze.** Run `evaluate.py`, rebuild the snapshot, update the README, commit and push |
| 9:00–10:30 a.m. | Rehearse twice, record, check the video under 3:00, upload as unlisted |
| 10:30–11:15 a.m. | Make the repo public; check the history for keys and names one last time; check the README links |
| **by 11:30 a.m.** | Submit the video link, repo link and note (30 min buffer before noon) |
| After noon | **Don't touch the repo or the video** |

---

## 10. Risks and fallbacks

| Risk | Fallback |
|---|---|
| Anthropic API down or out of credit while recording | Cached summaries in `ai.py` are reused; otherwise the template is labelled clearly. Record AI summaries early |
| Mailpit won't install | Docker: `docker run -p 8025:8025 -p 1025:1025 axllent/mailpit` |
| A new feature breaks the demo | `git checkout v-demo-safe` and record from there |
| Running out of time | Stop after Phase 1; the tool already meets every must-have and all four extra ideas |
| History still has personal info | Fresh repo with a clean history (section 3, option b) |
| Video goes over 3:00 | Cut the "Test alert levels" glance first |

---

## 11. Finalist call prep (Dec 31, 10 min)

Practise each of these until it takes under a minute:
1. Start Mailpit and `python run.py` from a fresh terminal.
2. **Change an alert level** (for example pain from 3 to 2): use "Apply these levels" on `/levels` (or edit `config.json` and restart). Show the new alerts on the dashboard, then send them.
3. Add an emergency word to `config.json` (for example "vomiting blood") and show it firing on a new check-in.
4. Run `python evaluate.py` and show the AI quality page.
5. Be ready to explain `check_summary` in one sentence: "Every number in the AI text must come from the facts, every alert must be named, blank answers must be mentioned, and diagnosis or advice words are blocked."
