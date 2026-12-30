"""Friendly names. People read "Patient 5" and "Nurse 1". The data, the rules, the AI checker and the
links keep the real codes (P005, N1), so nothing underneath changes."""
from __future__ import annotations

import re

_CODE = re.compile(r"(?<![\w/|])(?:P(\d{3})|N(\d{1,2}))(?!\w)")
# Left alone: scripts, styles, text boxes, and anything in <code>, where the real code is shown on purpose.
_HTML = re.compile(r"(<(script|style|textarea|code)\b.*?</\2>|<[^>]+>)", re.S | re.I)
_LABEL = re.compile(r'(\b(?:aria-label|title)=")([^"]*)(")')


def friendly(text: str) -> str:
    return _CODE.sub(lambda m: f"Patient {int(m[1])}" if m[1] else f"Nurse {int(m[2])}", text)


def friendly_page(html: str) -> str:
    """Changes the words people see, never links, form values or scripts."""
    out, at = [], 0
    for m in _HTML.finditer(html):
        out.append(friendly(html[at:m.start()]))
        out.append(m[0] if m[2] else _LABEL.sub(lambda a: a[1] + friendly(a[2]) + a[3], m[0]))
        at = m.end()
    return "".join(out) + friendly(html[at:])
