# Health Alerts

Patry AI Hackathon, Project 5 (Mindstride). A tool that reads daily patient check-ins and emails a short alert to the care team when a patient gets worse.

> **Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.**

**Read-only snapshot of the results:** https://redhasanh1.github.io/health-alerts/ (the working tool runs locally, see below).

**Rules decide who gets an alert. AI writes what changed, and code checks every AI summary before it is sent.**

**Project guide:** start the tool and open http://localhost:5050/guide for the architecture, tools, workflow, logic and design.

## Run it

Needs Python 3.10+ and [Mailpit](https://mailpit.axllent.org/) (free local test inbox).

**Mac or Linux**

```bash
brew install mailpit            # or: docker run -p 8025:8025 -p 1025:1025 axllent/mailpit
mailpit                         # test inbox at http://localhost:8025

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add ANTHROPIC_API_KEY for AI summaries (optional)
python run.py                   # nurse dashboard http://localhost:5050, patient side http://localhost:5051
python evaluate.py              # test set, results on the "AI quality" page
```

**Windows (PowerShell)**

Download `mailpit-windows-amd64.zip` from the [Mailpit releases](https://github.com/axllent/mailpit/releases/latest), unzip it and run `mailpit.exe`. Then:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env          # add ANTHROPIC_API_KEY for AI summaries (optional)
.venv\Scripts\python run.py     # nurse dashboard :5050, patient side :5051
.venv\Scripts\python evaluate.py
```

Without an API key everything still runs, and summaries come from a plain template (the dashboard and emails say so).

## What it does (the four video steps)

1. **Loads the check-ins** from `data/sample_data.xlsx`. It lists blank answers (left out, never counted as 0) and missed days (skipped).
2. **Usual level and what changed.** Usual level = average of the first 3 check-ins. Each later check-in shows its change from usual, as a table and a chart per patient.
3. **Who gets an alert and who doesn't, for all ten patients**, with the biggest change for those who don't.
4. **Alert emails in the test inbox.** One email per check-in that sets off an alert, with both alerts in one email if there are two. Each has an AI summary that matches the rule numbers.

## The rules (from the data file's Alerts tab)

| Alert | When |
|---|---|
| Pain | 3 or more above usual |
| Mood | 2 or more below usual |
| Sleep | 2.5 or more hours below usual, two check-ins in a row (the last two the patient did) |
| Emergency words | symptoms include "chest pain", "can't breathe" or "fainted", on any day |

The levels are in `config.json`. Result on the sample data: **8 alert emails for 6 patients** (P003 x2, P005 x2, P007, P008, P009, P010). No alert for P001, P002, P004 or P006.

Choices where the rules leave room:
- Emergency words are matched without caring about capitals, hyphens ("chest-pain") or the kind of apostrophe, and "cannot breathe" also counts. A phrase written with a negation ("no chest pain") still alerts, because missing a real emergency is worse than an extra email, but it is flagged "please read it".
- Emergency words count on the first three days too (P010 fainted on day 2).
- A usual level uses only the answers given (P009's usual mood is from 2 answers).
- For sleep, "two check-ins in a row" skips missed days (P008: Dec 4 and Dec 6) and check-ins with a blank sleep answer.

## Who is seen first, and by which nurse

The rules decide who gets an alert. Plain code (`healthalerts/waiting.py`, no AI) then decides the order and the nurse:

1. Emergency words always go first.
2. Then patients with two alerts at once, or alerts on more than one check-in.
3. Then patients with one alert. After 60 minutes of waiting they move up a step, but never above an emergency.

Inside each step: waiting too long first, then getting worse before getting better, then the longest wait. "Getting worse" compares the last two check-ins with the patient's own usual level.

- Each alert email goes to **one nurse who is free**, or to the lead nurse if nobody is. **An emergency never waits behind a routine alert:** if no nurse is completely free, it goes to a nurse who was only *asked* to see a patient without emergency words, and that patient goes back to the front of the line. A nurse who is already with a patient is never taken away. It is still one email per check-in. A second alert goes to the nurse who already has the patient.
- **Who are you?** (`/who`): four big buttons, N1, N2, N3 and Lead nurse. The browser remembers the choice for a shift. A nurse's home is the dashboard; they can only take patients for themselves and only see their own alert emails. The lead nurse sees every nurse and can assign anyone. No passwords: the brief lets us skip sign-in, so this prevents mistakes, not misuse.
- **Red, yellow, green.** Red = alert by the brief's rules: emailed, taken first. Yellow = small change (at least two thirds of the way to an alert line, a blank answer, or worrying words): not emailed, taken once every red patient has a nurse. Green = clean: a nurse just presses Acknowledge. The cut-off is `small_change` in `config.json`.
- **Nurse dashboard** (`http://localhost:5050`, "Who needs help"): every patient who needs a nurse, grouped Emergency → 2 or more alerts → 1 alert, each card with the numbers, the reasons and a **Take** button. The **You** box says what to do next (your next patient, or Done with the one you're with). **Your alert emails** lists this nurse's emails, read live from the test inbox (Mailpit), with links to open each one. **New check-ins** lists every check-in sent on the patient side, normal ones too, and what the tool did with it. It updates by itself every 5 seconds; two nurses can never take the same patient (the second sees "Too late: N1 already took P007"). To use it from two computers on the same Wi-Fi: `HOST=0.0.0.0 python run.py`.
- **Who is free** (`/nurses`), for the lead nurse: each nurse's status in words (free, asked to see, or busy with a patient, with a Done button), and the waiting list with an **Assign** picker on every patient. Busy nurses are greyed out.
- A new check-in that sets off an alert is emailed straight away.
- The nurse IDs are made up. The steps and minutes are our own choices for this prototype, not medical rules. They are in `config.json`.

### What else moves a patient in the line

- **Went quiet:** no check-in for 2 days or more, counted to the newest check-in from anyone. Shown on the dashboard, never emailed.
- **Pretend monitor** (on each patient page): made-up heart rate, blood pressure and oxygen, with a new reading every 2 seconds. It says only if the patient is moving away from their **own** usual or back to it, by comparing averages of 5 readings. **There is no real device, and it never sets off an alert.** The demo buttons move the readings.
- **Check these too:** the rules have only three emergency phrases. If a patient writes other worrying words ("dying", "heart attack", see `look_words` in `config.json`) or skips a question in their newest check-in, the first page asks a nurse to read it. If they skip every question but write something, it is marked as a possible emergency whatever the words are. This is not an alert and sends no email, so the given rules are not changed. The word list is our own and can miss things.
- **Blind spots:** the dashboard warns when a rule can never work for a patient. P006's usual pain is 7.3, so an alert needs 10.3, but the scale ends at 10. The given rules are not changed.

## How the AI is used and checked

- Code builds the facts for each alert: today's numbers, usual level, change, blank answers and the patient's words. Claude (`claude-opus-5-6`, Anthropic API) turns them into a 2 to 3 sentence summary for a nurse.
- `check_summary()` checks each summary before it is used:
  - every number must belong to the metric it is written after, so a real number in the wrong place is caught too
  - the usual level, the size of the change and its direction (up or down) must be right
  - every alert must be named, and the usual level and today's number must appear
  - emergency text must be quoted exactly
  - blank answers must be mentioned (the word "pain" inside a quote like "chest pain" doesn't count)
  - diagnosis, cause and advice words are not allowed (for example "blood clot", "could indicate", "should call", "recommend")
- If a summary fails, Claude gets the list of problems and one retry. If it fails again, a plain template is used, and the email says so.
- `evaluate.py` is the test set:
  - the expected alerts for all 10 patients, worked out by hand from the Alerts tab
  - 11 tricky cases: curly apostrophe, backtick, hyphen, capitals, exactly at the level, just under it, one bad night, blank answers, two alerts on one check-in, negation
  - 92 waiting list, nurse, monitor, dashboard and saved-summary tests: the order, one nurse per alert, and nobody lost
  - an attack on our own checker: code breaks 16 true summaries in 748 ways (wrong numbers, swapped numbers, wrong direction, added advice and more), and the checker must block every one. The first run let 7 through, so we fixed the checker. It now catches 748 of 748
  - 15 planted bad or good summaries that the checker must catch or let through
  - every real AI summary, with its retries

## Extras

- **Most urgent first:** emergencies on top, then how far past the alert level.
- **One page per patient:** the week as a table and charts against the usual level and the alert level.
- **Slow changes the rules miss:** 2+ check-ins in a row at two thirds of an alert level, for example P004's pain +2 for three days. Shown on the dashboard, never emailed.
- **Test different alert levels:** see who would get an alert at other levels, with no emails sent.
- **Try to fool the checker** (`/fool`): write a false summary and see it blocked, with the reasons.
- **More made-up patients** (button on *Patient side*): adds 10 extra made-up patients (P011 to P020: 4 red, 3 yellow, 3 green by the last 2 days, `data/more_data.xlsx`, built by `python make_more_data.py`) for a busier ward: 3 emergencies, two alerts in one email, sleep two days in a row, a value exactly on the alert level, missed days, blank answers, a patient who went quiet, worrying words not on the list, and short sleep that is *not* two days in a row (no alert). With it on: 20 emails for 16 patients. The brief's sample file is never changed. Turn it off and the result is the sample's 8 emails for 6 patients again, and the tests always use the sample only.
- **Patient side** (its own address, `http://localhost:5051`): the patient half of the demo, separate from the nurse dashboard. A check-in with no alert is saved and shows on the nurse dashboard under New check-ins; a check-in that sets off an alert is also emailed to one nurse straight away. At the top, **When is it an alert?** shows the brief's rules from `config.json` (usual level = average of the first 3 check-ins; alert if pain 3+ above usual, mood 2+ below, sleep 2.5+ h below on 2 check-ins in a row, or emergency words). Below it, **every sample check-in** from the data file is a button in a grid (one row per patient, one column per day), labelled with what the rules will say: sets usual level, normal, or alert. After **Reset** the nurse dashboard is empty (every section still shown). Click a patient's next check-in to send it, or "Send all" for a day: a normal check-in shows on the nurse dashboard under New check-ins; an alert or emergency is also emailed to one nurse in Mailpit and shows under Needs a nurse. Each patient's check-ins go in date order, so the first 3 make the usual level. (We have no live patients, so this stands in for check-ins arriving.) Nurses never send emails, so the nurse dashboard has no send button.
- **Add one check-in yourself** (also on Patient side): add a made-up check-in with emergency words, a blank answer and so on, and see the result straight away. A second check-in on the same day, a bad date or an impossible number is refused with the reason.

## What doesn't work yet, or is mocked

- Emails go only to the local Mailpit test inbox, never a real address.
- It runs when you open it. There is no schedule and no sign-in (both out of scope in the brief), so anyone can use any nurse's screen.
- All nurse addresses (`n1@test.local` and so on) arrive in the same Mailpit inbox. The To line shows who each email is for.
- Data comes only from the given Excel file plus check-ins you add in the tool, which are stored in `data/extra_checkins.json`.
- Emergency word matching is plain text. Spelling mistakes (for example "fanted") are not caught.
- The monitor is pretend. Connecting a real device is not built.
- The checker catches wrong numbers and banned words, but it can't prove a sentence is a fair summary. That's why the rule results are always shown in the email next to the AI summary.

## Tools used

- Python, Flask, openpyxl, python-dotenv, Mailpit (test inbox)
- Anthropic API (Claude) for the summaries
- AI coding assistant (Claude) used to help write the code
