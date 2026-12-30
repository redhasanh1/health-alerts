# Video plan (under 3 minutes, camera off, no names)

Before recording: start Mailpit and `python run.py`, click "Reset demo" at the bottom of More, "Show the working", empty the Mailpit inbox.

1. (0:00 to 0:20) Open More, "Show the working". "This reads the 69 check-ins from the Excel file." Point at section 1: blank answers left out, Patient 8's missed day skipped.
2. (0:20 to 0:50) Click Who needs help, then Patient 5. "Usual level is the average of the first three check-ins: mood 4, sleep 7.3 hours. On Dec 5 mood dropped to 2 and sleep was 4.5 hours two check-ins in a row, so both alerts go in one email."
3. (0:50 to 1:15) Back to Who needs help. "Six of ten patients get an alert, grouped by how urgent they are. The small circle is the patient's usual number. The big one is the number that set off the alert. Patient 3's pain went from 2 to 6. The other four have no alert."
4. (1:15 to 1:45) Open Patient side and click "Play the sample check-ins": each alert appears, its summary types out, and it says which nurse got it. Then open Emails (the test inbox) and point at the To column: each alert went to one nurse, or the lead nurse. Open the first Patient 5 email. "Rules decided the alert, AI wrote this summary, and the numbers match the rule results under it. The tool checked every number before sending."
5. (1:45 to 2:20) Tricky case: on Patient side, click tile 1, "Emergency, and skipped the pain question", and point at Pain on "No answer". Click "Send check-in". It emails itself. Show the email that says pain was not given, then Who is free with Patient 1 at the top of the waiting list. Open a nurse screen: "One patient, one button."
6. (2:20 to 2:50) Best extra: More, "Can we trust the AI?", "Try to fool the checker". Click "Today and usual swapped", then "Check it", and show Blocked. Then: "We also attacked our own checker with 748 broken summaries. The first run let 7 through, so we fixed it. Now it catches all 748." If there is time, show the pretend monitor and say it is pretend. Numbers to have ready: "21 of 21 rule tests, the checker caught all 12 planted mistakes, like swapping today's number with the usual one or guessing a blood clot, and 8 of 8 AI summaries passed on the first try." Quick look at "Try other rules" and Slow changes (Patient 4).

# Note for the submission form (paste this)

How to run: install Mailpit and start it (test inbox at localhost:8025). Then run: python3 -m venv .venv, source .venv/bin/activate, pip install -r requirements.txt, then python run.py and open localhost:5050 (Windows steps are in the README). For AI summaries, sign in with ant auth login or put ANTHROPIC_API_KEY in a .env file. Without it the tool still runs with template summaries. Alert levels are in config.json. Run python evaluate.py for the test set. Full steps are in the README.

AI tools and ready made code used: Claude (Anthropic API, claude-opus-5-6) writes the alert summaries, and code checks every summary before it is sent. An AI coding assistant (Claude) helped write the code. Open source: Python, Flask, openpyxl, python-dotenv, Mailpit.
