"""A pretend bedside monitor. Every reading is made up by this file. There is no real device.

It never sets off an alert: only the rules in rules.py do that. It only says whether a patient is
moving away from their OWN usual readings or back to them, which helps order the waiting list.
It never says what is normal or dangerous.

Direction compares averages, not single readings, so one odd reading changes nothing:
  distance from usual (last 5 readings)  against  distance from usual (the 5 readings, 5 earlier)
"""
from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "data" / "monitor.json"
LOCK = threading.RLock()
TICK = 2           # seconds between readings
RAMP = 40          # readings to drift all the way out, or back
SHOW = 40          # readings on the chart
AWAY, FAR, BACK, STEADY = "moving away from usual", "still away from usual", "moving back to usual", "steady"
MODES = {"away": 1, "back": -1, "steady": 0}
LABEL = "Pretend monitor, made-up readings"

# name, unit, (range the made-up usual is picked from), wobble, how far the pretend drift goes
VITALS = {
    "heart": ("Heart rate", "beats a minute", (62, 78), 1.5, 28),
    "top": ("Blood pressure, top number", "", (112, 126), 2.0, 24),
    "bottom": ("Blood pressure, bottom number", "", (70, 80), 1.5, 14),
    "oxygen": ("Oxygen", "%", (97, 98), 0.4, -5),
}


def _load():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def clear():
    with LOCK:
        if STATE.exists():
            STATE.unlink()


def set_mode(pid: str, mode: str, now: float | None = None):
    """The demo buttons: away, steady or back."""
    if mode not in MODES:
        return
    tick = int((time.time() if now is None else now) // TICK)
    with LOCK:
        s = _load()
        f, _ = _drift(s.get(pid, []), tick)
        s[pid] = (s.get(pid, []) + [[tick, mode, f]])[-20:]
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(s), encoding="utf-8")


def _drift(steps, tick) -> tuple[float, str]:
    """How far out the pretend drift is at a reading, from 0 (usual) to 1. Steps are [reading, mode, start]."""
    for at, mode, start in reversed(steps):
        if tick >= at:
            return min(1.0, max(0.0, start + MODES[mode] * (tick - at) / RAMP)), mode
    return 0.0, "steady"


def usual(pid: str) -> dict:
    return {k: random.Random(f"{pid}-{k}").randint(*v[2]) for k, v in VITALS.items()}


def reading(pid: str, steps, tick: int) -> dict:
    """One made-up reading. The same patient and moment always give the same numbers."""
    f, _ = _drift(steps, tick)
    base = usual(pid)
    out = {}
    for k, (_, _, _, wobble, far) in VITALS.items():
        v = base[k] + f * far + random.Random(f"{pid}-{k}-{tick}").uniform(-wobble, wobble)
        out[k] = round(min(100, v) if k == "oxygen" else v)
    return out


def direction(rows: list[dict], base: dict) -> str:
    """Average distance from this patient's own usual: the last 5 readings against 5 earlier ones."""
    def distance(part):
        # Each vital is divided by its own full drift, so all four count the same.
        return sum(abs(r[k] - base[k]) / abs(VITALS[k][4]) for r in part for k in VITALS) / (len(part) * len(VITALS))
    if len(rows) < 15:
        return STEADY
    change = distance(rows[-5:]) - distance(rows[-15:-10])
    if abs(change) > 0.1:
        return AWAY if change > 0 else BACK
    return FAR if distance(rows[-5:]) > 0.5 else STEADY


def look(pid: str, now: float | None = None) -> dict:
    tick = int((time.time() if now is None else now) // TICK)
    steps = _load().get(pid, [])
    rows = [reading(pid, steps, t) for t in range(tick - SHOW + 1, tick + 1)]
    base = usual(pid)
    return {"patient": pid, "label": LABEL, "direction": direction(rows, base), "mode": _drift(steps, tick)[1],
            "vitals": [{"key": k, "name": v[0], "unit": v[1], "usual": base[k], "now": rows[-1][k],
                        "history": [r[k] for r in rows]} for k, v in VITALS.items()]}


def way(pid: str) -> str:
    """Direction only. Patients whose pretend monitor was never moved are steady."""
    return look(pid)["direction"] if pid in _load() else STEADY
