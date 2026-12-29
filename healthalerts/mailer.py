"""Sends alert emails to a local test inbox (Mailpit) only."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from html import escape

from .ai import DISCLAIMER

SMTP_HOST = os.environ.get("SMTP_HOST", "localhost")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "1025"))  # Mailpit default
TO = os.environ.get("ALERT_TO", "care-team@test.local")
FROM = "health-alerts@test.local"

SOURCE_LABEL = {
    "ai": "Written by AI, passed all checks",
    "ai_retry": "Written by AI, passed all checks on the second try",
    "template": "AI summary unavailable or failed checks, plain template used",
}


def build(patient: dict, result, summary: dict) -> EmailMessage:
    c = result.checkin
    kinds = [a.kind for a in result.alerts]
    names = " + ".join(k.capitalize() for k in kinds)
    urgent = "URGENT " if "emergency" in kinds else ""
    msg = EmailMessage()
    msg["Subject"] = f"{urgent}Health alert: {patient['id']} ({names}) {c.date}"
    msg["From"] = FROM
    msg["To"] = TO

    rows = "".join(f"<li>{escape(a.text)}</li>" for a in result.alerts)
    missing = (f"<p><b>Not given today:</b> {', '.join(result.missing)} (left out, not counted as 0)</p>"
               if result.missing else "")
    checks = ("All checks passed: numbers match, every alert named, no diagnosis or advice words."
              if not summary["checks"] else "Checks failed: " + "; ".join(summary["checks"]))
    html = f"""<div style="font-family:Arial,sans-serif;max-width:620px">
<div style="background:#fff4e5;border:1px solid #f0b46c;padding:8px 12px;font-size:12px">{escape(DISCLAIMER)}</div>
<h2 style="margin:14px 0 4px">{escape(urgent)}{escape(patient['id'])}: {escape(names)} alert</h2>
<div style="color:#555">Check-in {escape(c.date)}, check-in number {result.index}</div>
<h3 style="margin:16px 0 4px">What changed</h3>
<p style="font-size:15px;line-height:1.45">{escape(summary['text'])}</p>
<div style="font-size:12px;color:#555">{escape(SOURCE_LABEL[summary['source']])}. {escape(checks)}</div>
<h3 style="margin:16px 0 4px">Rule results (from code, not AI)</h3>
<ul>{rows}</ul>
{missing}
<p><b>Patient's own words:</b> {escape(c.symptoms or '(none)')}</p>
<p style="font-size:12px;color:#777">{escape(DISCLAIMER)}</p></div>"""
    text = (f"{DISCLAIMER}\n\n{urgent}{patient['id']}: {names} alert, check-in {c.date}\n\n"
            f"What changed: {summary['text']}\n({SOURCE_LABEL[summary['source']]}. {checks})\n\n"
            "Rule results:\n" + "\n".join(f"- {a.text}" for a in result.alerts) +
            (f"\nNot given today: {', '.join(result.missing)}" if result.missing else "") +
            f"\n\nPatient's own words: {c.symptoms or '(none)'}\n\n{DISCLAIMER}\n")
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


def send(msg: EmailMessage):
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=5) as s:
        s.send_message(msg)
