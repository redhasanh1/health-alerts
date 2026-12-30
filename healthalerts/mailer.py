"""Sends alert emails to a local test inbox (Mailpit) only."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from html import escape

from .ai import DISCLAIMER
from .names import friendly, friendly_page
from .rules import fmt
from .waiting import LEAD, plain_words

SMTP_HOST = os.environ.get("SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "1025"))  # Mailpit default
TO = os.environ.get("ALERT_TO", "care-team@test.local")
FROM = "health-alerts@test.local"
APP_URL = "http://localhost:5050"

SOURCE_LABEL = {
    "ai": "Written by AI, passed all checks",
    "ai_retry": "Written by AI, passed all checks on the second try",
    "template": "Plain template summary, not written by AI",
}


def subject(patient: dict, result, nurse: str | None = None) -> str:
    """The inbox alone tells the nurse who, what, how much, and whose it is."""
    parts = []
    for a in result.alerts:
        if a.kind == "emergency":
            parts.append(f'"{a.phrase}"')
        else:
            u = " h" if a.kind == "sleep" else ""
            ref = "before" if "previous check-in" in a.text and not a.previous else "usual"   # the last-2-days rule compares with the day before
            parts.append(f"{a.kind} {fmt(a.value)}{u}, {ref} {fmt(a.usual)}{u}")
    nth = [r.checkin.date for r in patient["alerts"]].index(result.checkin.date) + 1
    urgent = "URGENT " if any(a.kind == "emergency" for a in result.alerts) else ""
    s = f"{urgent}{patient['id']}: {', '.join(parts)} ({result.checkin.date})"
    if nth > 1:
        s += f", alert {nth} for this patient"
    if nurse:
        s += ", for the lead nurse" if nurse == LEAD else f", for {nurse}"
    return s


def build(patient: dict, result, summary: dict, nurse: str | None = None) -> EmailMessage:
    """One email, one nurse. The top half is all a nurse needs; the proof is under it."""
    c = result.checkin
    pid = patient["id"]
    urgent = any(a.kind == "emergency" for a in result.alerts)
    lead = nurse == LEAD
    who = "the lead nurse" if lead else nurse
    msg = EmailMessage()
    msg["Subject"] = friendly(subject(patient, result, nurse))
    msg["From"] = FROM
    msg["To"] = f"{nurse.lower()}@test.local" if nurse else TO

    lines = plain_words(patient, c.date)
    link = f"{APP_URL}/nurses" if lead else f"{APP_URL}/nurse/{nurse}"   # asks who they are once, then opens their dashboard
    button = "Open the waiting list" if lead else "Open your dashboard"
    note = "No nurse is free right now, so this came to you." if lead else ""
    missing = f"Not given in this check-in: {', '.join(result.missing)} (left out, not counted as 0)." if result.missing else ""
    checks = ("Summary checked: the numbers match, every alert is named, no diagnosis or advice words."
              if not summary["checks"] else "Checks failed: " + "; ".join(summary["checks"]))
    bar = "#c62828" if urgent else "#0b7a75"
    rows = "".join(f"<li>{escape(a.text)}</li>" for a in result.alerts)
    big = "".join(f'<div style="font-size:21px;line-height:1.35;font-weight:bold;color:#073b3a">{escape(x)}</div>' for x in lines)
    go = (f'<p style="margin:20px 0"><a href="{escape(link)}" style="background:#0b7a75;color:#fff;text-decoration:none;'
          f'font-size:17px;font-weight:bold;padding:13px 24px;border-radius:6px;display:inline-block">{escape(button)}</a></p>'
          if nurse else "")
    html = f"""<div style="font-family:Arial,sans-serif;max-width:560px;color:#12302f">
<div style="font-size:12px;color:#444;padding:0 0 8px">{escape(DISCLAIMER)}</div>
<div style="background:{bar};color:#fff;padding:14px 20px;border-radius:8px 8px 0 0;font-size:19px;font-weight:bold">{'URGENT &nbsp; ' if urgent else ''}{escape(pid)}{f' <span style="font-weight:normal;font-size:15px">&nbsp; for {escape(who)}</span>' if who else ''}</div>
<div style="border:1px solid #c5d5d3;border-top:0;border-radius:0 0 8px 8px;padding:20px">
{big}
{f'<p style="margin:10px 0 0">{escape(note)}</p>' if note else ''}{go}
<p style="font-size:15px;line-height:1.5;margin:16px 0 6px"><b>What changed</b><br>{escape(summary['text'])}</p>
<div style="font-size:12px;color:#555">{escape(SOURCE_LABEL[summary['source']])}. {escape(checks)}</div>
<div style="border-top:1px solid #dde6e5;margin-top:18px;padding-top:12px;font-size:13px;color:#333"><b>Rule results (from code, not AI)</b>, <code>{escape(pid)}</code>, check-in {escape(c.date)}
<ul style="margin:6px 0;padding-left:20px">{rows}</ul>{escape(missing)}
<div>Patient's own words: {escape(c.symptoms or '(none)')}</div></div></div></div>"""
    text = (f"{DISCLAIMER}\n\n{'URGENT ' if urgent else ''}{pid}{f', for {who}' if who else ''}\n" + "\n".join(lines) + "\n"
            + (f"{note}\n" if note else "") + (f"\n{button}: {link}\n" if nurse else "")
            + f"\nWhat changed: {summary['text']}\n({SOURCE_LABEL[summary['source']]}. {checks})\n\n"
            f"Rule results, check-in {c.date}:\n" + "\n".join(f"- {a.text}" for a in result.alerts)
            + (f"\n{missing}" if missing else "") + f"\nPatient's own words: {c.symptoms or '(none)'}\n")
    msg.set_content(friendly(text))
    msg.add_alternative(friendly_page(html), subtype="html")
    return msg


def build_taken(patient: dict, nurse: str, nurses: list[str]) -> EmailMessage:
    """A red patient now has a nurse: one email to every nurse (and the lead nurse), so nobody else goes."""
    pid = patient["id"]
    who = "the lead nurse" if nurse == LEAD else nurse
    newest = patient["alerts"][-1] if patient.get("alerts") else None
    urgent = bool(newest) and any(a.kind == "emergency" for a in newest.alerts)
    msg = EmailMessage()
    msg["Subject"] = friendly(f"{pid} is being treated by {who}" + (" (was URGENT)" if urgent else " (red alert)"))
    msg["From"] = FROM
    msg["To"] = ", ".join(f"{n.lower()}@test.local" for n in [*nurses, LEAD])
    alert = "".join(f"<li>{escape(a.text)}</li>" for a in newest.alerts) if newest else ""
    html = f"""<div style="font-family:Arial,sans-serif;max-width:560px;color:#12302f">
<div style="font-size:12px;color:#444;padding:0 0 8px">{escape(DISCLAIMER)}</div>
<div style="background:#2e7d32;color:#fff;padding:14px 20px;border-radius:8px 8px 0 0;font-size:19px;font-weight:bold">{escape(pid)} is being treated by {escape(who)}</div>
<div style="border:1px solid #c5d5d3;border-top:0;border-radius:0 0 8px 8px;padding:20px">
<p style="font-size:16px;margin:0 0 10px">{escape(who[0].upper() + who[1:])} took this red patient. <b>No one else needs to go.</b></p>
{f'<div style="font-size:13px;color:#333"><b>The alert</b> (check-in {escape(newest.checkin.date)})<ul style="margin:6px 0;padding-left:20px">{alert}</ul></div>' if newest else ''}
<p style="margin:16px 0 0"><a href="{APP_URL}/" style="color:#0b7a75">Open the nurse dashboard</a></p>
<div style="font-size:12px;color:#555;margin-top:12px">Sent to every nurse on the team.</div></div></div>"""
    text = (f"{DISCLAIMER}\n\n{pid} is being treated by {who}. No one else needs to go.\n"
            + (f"\nThe alert (check-in {newest.checkin.date}):\n" + "\n".join(f"- {a.text}" for a in newest.alerts) + "\n" if newest else "")
            + f"\nNurse dashboard: {APP_URL}/\nSent to every nurse on the team.\n")
    msg.set_content(friendly(text))
    msg.add_alternative(friendly_page(html), subtype="html")
    return msg


def send(msg: EmailMessage):
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=5) as s:
        s.send_message(msg)
