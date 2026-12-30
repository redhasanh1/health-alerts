"""Makes data/more_data.xlsx: 10 more made-up patients (P011 to P020), so the demo has 20.

Everything here is made up. No real patient is described. Same layout as the sample file
(sheets "Patients" and "Check-ins"), same week (December 1 to 7, 2026).

Built for the last-2-days rule ("compare_to": "previous"): the colour is the newest check-in against the
one before it. At the end of the week: 4 red, 3 yellow, 3 green.
  red    = a big jump on Dec 7 (pain up 3+, mood down 2+, sleep down 2.5 h+) or emergency words
  yellow = a small jump on Dec 7 (pain up 1+, mood down 1, sleep down 1 h+)
  green  = no jump on Dec 7

The brief's sample file is never changed.

Run: python make_more_data.py
"""
from pathlib import Path

import openpyxl

OUT = Path(__file__).resolve().parent / "data" / "more_data.xlsx"
D = [f"2026-12-0{i}" for i in range(1, 8)]

# id, about, then one row per day: (mood, pain, sleep, symptoms).
# What each patient is meant to show is in the comment.
PATIENTS = [
    # Red
    ("P011", "Age 38, after shoulder surgery", [(4, 3, 7, "Sore shoulder"), (4, 3, 7, None), (4, 2, 7.5, None), (4, 2, 7, None), (4, 2, 7.5, None), (4, 2, 7, None), (3, 6, 6.5, "Shoulder much worse today")]),  # red: pain 2 -> 6
    ("P012", "Age 69, after a fall", [(4, 2, 7, "Bruised hip"), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, "Chest pain when I stood up")]),  # red: emergency words, numbers the same
    ("P013", "Age 24, sports injury", [(4, 4, 8, "Sore ankle"), (4, 4, 8, None), (4, 3, 8, None), (4, 3, 8, None), (4, 3, 8, None), (4, 3, 8, None), (2, 3, 7.5, "Feeling down, can't play")]),  # red: mood 4 -> 2
    ("P014", "Age 42, night shift worker", [(4, 1, 7, None), (4, 1, 7, None), (4, 1, 7.5, None), (4, 1, 7, None), (4, 1, 7, None), (4, 1, 7, None), (4, 1, 4, "Long shift, barely slept")]),  # red: sleep 7 -> 4
    # Yellow
    ("P015", "Age 45, long-term back pain", [(3, 4, 7, "Back ache"), (3, 4, 7, None), (3, 4, 7, None), (3, 4, 7, None), (3, 4, 7, None), (3, 4, 7, None), (3, 5, 7, "Back a bit stiffer")]),  # yellow: pain 4 -> 5
    ("P016", "Age 36, new parent", [(4, 2, 6.5, None), (4, 2, 6.5, None), (4, 2, 6.5, None), (4, 2, 6.5, None), (4, 2, 6.5, None), (4, 2, 6.5, None), (4, 2, 5.5, "Baby up in the night")]),  # yellow: sleep 6.5 -> 5.5
    ("P017", "Age 49, migraines", [(4, 3, 7, "Headache"), (4, 3, 7, None), (4, 3, 7, None), (4, 3, 7, None), (4, 3, 7, None), (4, 3, 7, None), (3, 3, 7, "Headache again")]),  # yellow: mood 4 -> 3
    # Green
    ("P018", "Age 52, diabetes", [(4, 1, 7, None), (4, 1, 7, None), (4, 1, 7, None), (4, 1, 7, "A bit thirsty"), (4, 1, 7, None), (4, 1, 7, None), (4, 1, 7, None)]),  # green: the same every day
    ("P019", "Age 31, broken wrist", [(4, 5, 7, "Wrist aches"), (4, 5, 7, None), (4, 4, 7, None), (4, 4, 7, None), (4, 3, 7.5, None), (5, 3, 7.5, None), (5, 2, 8, None)]),  # green: getting better
    ("P020", "Age 59, after hip surgery", [(4, 3, 7, "Sore hip"), (4, 3, 7, None), (4, 3, 7, None), (4, 7, 6.5, "Hip hurts a lot"), (4, 4, 7, None), (4, 3, 7, None), (4, 3, 7, None)]),  # green now: red on Dec 4 (pain 3 -> 7, emailed), back to normal since
]


def main():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Read this first"
    ws.append(["Everything here is made up. No real patient is described."])
    ws.append(["Extra patients for the demo only. The brief's sample file is not changed."])
    pts = wb.create_sheet("Patients")
    pts.append(["Patient", "About them"])
    rows = wb.create_sheet("Check-ins")
    rows.append(["Patient", "Date", "Mood (1 to 5)", "Pain (0 to 10)", "Sleep (hours)", "Symptoms"])
    for pid, about, days in PATIENTS:
        assert len(days) == 7, pid
        pts.append([pid, about])
        for date, d in zip(D, days):
            if d:
                rows.append([pid, date, *d])
    OUT.parent.mkdir(exist_ok=True)
    wb.save(OUT)
    print(f"Wrote {OUT.name}: {len(PATIENTS)} patients, {rows.max_row - 1} check-ins")


if __name__ == "__main__":
    main()
