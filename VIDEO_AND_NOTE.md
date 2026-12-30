# Video script: 2 minutes 52 seconds, three speakers

Camera off, no names. Anything after 3:00 isn't scored.

## Before you record

1. Open the patient side. The top box must say "When is it an alert? the brief's rules". If it says "red, yellow or green?", the wrong rules are on. Don't film.
2. Scroll down. If it says "More made-up patients: On", click "Back to the 10 sample patients".
3. On the nurse dashboard, click "Who are you?" and pick Lead nurse.
4. Do one full practice run. This also makes the summaries load fast.
5. Click "Reset: empty dashboard" on the patient side. Then delete all emails in the test inbox.
6. Open four tabs in this order: guide (use the filming link), patient side, nurse dashboard, test inbox.

Pages: guide http://localhost:5050/guide?film=1#overview, patient side http://localhost:5051, nurse dashboard http://localhost:5050, test inbox http://localhost:8025

## Speaker 1 (0:00 to 0:58)

**0:00 to 0:18. Project guide, Overview** (Introduction)  
Do: Start here. Scroll slowly to the four must-haves.  
Say: "Patients can send a short check-in every day: mood, pain, sleep and how they feel. Nurses can't read them all, so they can miss someone getting worse. We built Health Alerts. Rules decide who gets an alert, AI writes what changed, and one nurse gets an email."

**0:18 to 0:29. Patient side** (Must-have 1)  
Do: Click "Send all 10 weeks". Wait about 2 seconds for the green message.  
Say: "This is the patient side. I'm sending in a full week for all ten made-up patients. The tool checks each one as it arrives."

**0:29 to 0:41. More, then Show the working** (Must-have 1)  
Do: Point at the five circles: 69, 2, 1, 6, 8.  
Say: "It loaded 69 check-ins from the Excel file. Two blank answers are left out, never counted as zero, and one missed day is skipped."

**0:41 to 0:58. Who needs help, then click Patient 5** (Must-have 2)  
Do: Point at the circles, then the charts.  
Say: "Here's Patient 5. Their usual level is the average of their first three check-ins: mood 4, sleep 7.3 hours. Then mood dropped to 2, and sleep was 4.5 hours, two check-ins in a row. That's two alerts."

## Speaker 2 (0:58 to 1:58)

**0:58 to 1:18. Who needs help** (Must-have 3)  
Do: Point at the red, yellow and green lists at the top. Then scroll to the red cards.  
Say: "Now all ten patients. Six are red, so they get an alert. Emergencies come first, like Patient 10, who fainted. Patient 4 is yellow: a small change, so no email. Patients 1, 2 and 6 are green. They're fine."

**1:18 to 1:38. Emails, then the Patient 5 email for December 5** (Must-have 4)  
Do: Point at the big numbers, then "What changed", then "Rule results".  
Say: "Each alert goes to one nurse, in a test inbox. This is Patient 5's email. AI wrote this summary, and the numbers match the rule results below it: mood 2, usually 4, and sleep 4.5, usually 7.3. Our code checked it before it was sent."

**1:38 to 1:58. Patient side, scroll down to "Pick an example"** (Tricky case)  
Do: Click example 1, then "Send check-in". Open Emails and click the new URGENT one.  
Say: Now a tricky one. This patient writes "chest pain", but skips the pain question. The tool emails a nurse straight away, marked urgent. It says the pain score was not given, instead of making one up.

## Speaker 3 (1:58 to 2:52)

**1:58 to 2:11. Who needs help, then click Patient 1** (Extra)  
Do: Click "Give to Nurse 2".  
Say: "The lead nurse gives this patient to Nurse 2 in one click. Every nurse is told, so two nurses don't go to the same patient."

**2:11 to 2:33. More, then "Can we trust the AI?", then "Try to fool the checker"** (Best extra)  
Do: Click "Today and usual swapped", then "Check it". Point at Blocked.  
Say: "But can we trust the AI? Let's try to fool it. I'll swap today's number with the usual one. Blocked. We attacked our own checker with 748 false summaries. At first, 7 got through. We fixed it, and now it blocks them all."

**2:33 to 2:44. More, then Try other rules** (Extra)  
Do: Move the Pain slider from 3 to 2.  
Say: "A clinic can also test other alert levels. If pain alerts start at 2 points instead of 3, alerts go from 9 to 14."

**2:44 to 2:52. Who needs help** (Ending)  
Do: Stop moving the mouse. End here.  
Say: "Health Alerts: the right patient, to one nurse, with numbers you can trust. Thank you."

## After you record

- Is it under 3:00? Anything after 3 minutes isn't scored.
- No names, faces, school or employer. Don't say each other's names.
- Check the YouTube channel name and profile picture too. Set the video to Unlisted.
- Don't record a Zoom or Teams call: it shows your names. Record only the screen.

# Note for the submission form (paste this)

How to run: install Mailpit and start it (test inbox at localhost:8025). Then run: python3 -m venv .venv, source .venv/bin/activate, pip install -r requirements.txt, then python run.py and open localhost:5050 (nurse dashboard) and localhost:5051 (patient side) (Windows steps are in the README). For AI summaries, sign in with ant auth login or put ANTHROPIC_API_KEY in a .env file. Without it the tool still runs with template summaries. Alert levels are in config.json. Run python evaluate.py for the test set. Full steps are in the README.

AI tools and ready made code used: Claude (Anthropic API, claude-opus-5-6) writes the alert summaries, and code checks every summary before it is sent. An AI coding assistant (Claude) helped write the code. Open source: Python, Flask, openpyxl, python-dotenv, Mailpit.
