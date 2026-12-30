"""Makes data/more_data.xlsx: 20 more made-up patients (P011 to P030) for a busier demo.

Everything here is made up. No real patient is described. Same layout as the sample file
(sheets "Patients" and "Check-ins"), same week (December 1 to 7, 2026).

The brief's sample file is never changed. The extra patients are only used when "More made-up
patients" is turned on in the app, so the sample result (8 emails for 6 patients) stays the same.

Run: python make_more_data.py
"""
from pathlib import Path

import openpyxl

OUT = Path(__file__).resolve().parent / "data" / "more_data.xlsx"
D = [f"2026-12-0{i}" for i in range(1, 8)]

# id, about, then one row per day: (mood, pain, sleep, symptoms) or None for a missed check-in.
# What each patient is meant to show is in the comment.
PATIENTS = [
    ("P011", "Age 38, after shoulder surgery", [(4, 3, 7, "Sore shoulder"), (4, 3, 7, None), (4, 2, 7.5, None), (4, 2, 7, None), (5, 2, 7.5, None), (4, 1, 7, None), (5, 1, 8, None)]),  # fine
    ("P012", "Age 69, after a fall", [(4, 3, 7, "Bruised hip"), (4, 3, 7, None), (4, 3, 7, None), (4, 4, 7, None), (3, 7, 6.5, "Hip hurts more"), (4, 5, 7, None), (4, 4, 7, None)]),  # pain alert Dec 5
    ("P013", "Age 52, diabetes", [(4, 1, 7, None), (4, 1, 7, None), (4, 2, 6.5, None), (4, 1, 7, "A bit thirsty"), (4, 2, 7, None), (4, 1, 7, None), (4, 1, 7.5, None)]),  # fine
    ("P014", "Age 24, sports injury", [(4, 4, 8, "Sore ankle"), (4, 4, 8, None), (4, 3, 8, None), (4, 3, 8, None), (3, 3, 8, None), (2, 3, 7.5, "Feeling down, can't play"), (3, 3, 8, None)]),  # mood alert Dec 6
    ("P015", "Age 80, lives with family", [(4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 6.5, None), (4, 3, 7, None), (3, 4, 6, "Chest pain after lunch"), (3, 3, 6.5, None)]),  # emergency Dec 6
    ("P016", "Age 45, long-term back pain", [(3, 5, 7, "Back ache"), (3, 5, 7, None), (3, 5, 7, None), (3, 5, 6.5, None), (3, 5, 4, "Couldn't get comfy"), (3, 5, 4, "Up all night"), (3, 5, 6, None)]),  # sleep alert Dec 6 (2 in a row)
    ("P017", "Age 33, after appendix surgery", [(4, 4, 7, "Sore tummy"), None, (4, 3, 7, None), (4, 3, 7, None), None, (4, 2, 7.5, None), (5, 1, 8, None)]),  # fine, missed days
    ("P018", "Age 58, arthritis", [(4, 3, 7, "Stiff hands"), (4, 3, 7, None), (4, 3, 7, None), (4, 4, 7, None), (3, 4, 7, None), (3, 5, 6.5, None), (2, 7, 6.5, "Hands and knees very sore")]),  # pain + mood, one email, Dec 7
    ("P019", "Age 63, getting over the flu", [(3, 2, 8, "Cough"), (3, 2, 8, "Cough"), (3, 2, 8, None), (3, 2, 7.5, "Still coughing"), None, None, None]),  # went quiet after Dec 4
    ("P020", "Age 27, anxiety", [(3, 1, 6, None), (3, 1, 6, None), (3, 1, 6, None), (3, 1, 6, None), (3, 1, 6, "Blacked out for a second at work"), (3, 1, 6, None), (3, 1, 6, None)]),  # worrying words, not on the list
    ("P021", "Age 74, after knee replacement", [(4, 4, 7, "Sore knee"), (4, 4, 7, None), (4, 4, 7, None), (4, 3, 7, None), (4, 3, 7, None), (4, 3, 6.5, None), (3, 3, 6, "Can't breathe properly tonight")]),  # emergency Dec 7
    ("P022", "Age 49, migraines", [(3, 4, 7, "Headache"), (3, None, 7, None), (3, 4, None, None), (3, 3, 7, None), (3, 4, 7, "Headache"), (4, 3, 7, None), (4, 3, 7.5, None)]),  # fine, blank answers
    ("P023", "Age 36, new parent", [(4, 2, 6, None), (4, 2, 6, None), (4, 2, 6, None), (3, 2, 5.5, None), (2, 2, 5.5, "Feeling low"), (2, 2, 5, "Feeling low again"), (3, 2, 5.5, None)]),  # mood alert Dec 5 and Dec 6
    ("P024", "Age 55, neck pain", [(4, 3, 7, "Stiff neck"), (4, 3, 7, None), (4, 3, 7, None), (4, 6, 7, "Neck worse"), (4, 4, 7, None), (4, 3, 7, None), (4, 3, 7, None)]),  # pain exactly on the line Dec 4
    ("P025", "Age 67, lives alone", [(4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7, None)]),  # fine
    ("P026", "Age 31, broken wrist", [(4, 5, 7, "Wrist aches"), (4, 5, 7, None), (4, 4, 7, None), (4, 4, 7, None), (4, 3, 7.5, None), (5, 3, 7.5, None), (5, 2, 8, None)]),  # fine, getting better
    ("P027", "Age 59, after heart surgery", [(4, 3, 7, "Sore chest scar"), (4, 3, 7, None), (4, 3, 7, None), (3, 6, 6, "Fainted getting out of bed"), (3, 4, 6.5, None), (4, 3, 7, None), (4, 3, 7, None)]),  # emergency + pain Dec 4
    ("P028", "Age 42, night shift worker", [(4, 1, 7, None), (4, 1, 7, None), (4, 1, 7, None), (4, 1, 4, "Long shift"), (4, 1, 7, None), (4, 1, 4, "Long shift"), (4, 1, 7, None)]),  # short sleep, never 2 in a row: no alert
    ("P029", "Age 70, back pain", [(3, 4, 7, "Back ache"), (3, 4, 7, None), (3, 4, 7, None), (3, 5, 7, None), (3, 6, 7, None), (3, 7, 6.5, "Back much worse"), (3, 8, 6, "Can hardly walk")]),  # pain alert Dec 6 and Dec 7
    ("P030", "Age 46, after gallbladder surgery", [(4, 3, 7, None), (4, 3, 7, None), (4, 2, 7, None), (4, 2, 7, None), (4, 2, 7.5, None), (4, 1, 7.5, None), (5, 1, 8, None)]),  # fine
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
