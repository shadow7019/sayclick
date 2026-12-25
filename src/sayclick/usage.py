"""Usage allowance: a daily cap on agent working time, in your control.

Skydive meters minutes of agent time against the plan's allowance, shows a
notice at 10-40%, pauses at 50% to ask, and stops the work at the end of the
allowance. Sayclick meters the same unit — seconds the agent spends on a task
— against a cap the user sets in the config (`[limits] daily_minutes`; 0, the
default, is off: with your own API key the meter is yours to switch on).

The total survives restarts in one file in the data folder (usage.json): the
day, seconds used, which notices went out, and whether the 50% pause was
asked. It resets at local midnight. The file never holds task text, screen
content or keys — only seconds and thresholds.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

FILE_NAME = "usage.json"
# Notices once each per day, in Skydive's style, as the share of the cap grows.
NOTICE_STEPS = (10, 20, 30, 40)
PAUSE_AT_PCT = 50.0  # the first run at or past this asks before it starts
MAX_FILE_BYTES = 8_192


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class UsageMeter:
    """Seconds of agent work today, against a daily cap, in one small file."""

    def __init__(self, data_dir: str | Path, cap_minutes: float, now: Callable[[], float] = time.time):
        self.path = Path(data_dir).expanduser() / FILE_NAME
        self.cap_s = max(0.0, float(cap_minutes)) * 60.0
        self._now = now
        self._day = today()
        self._used_s = 0.0
        self._notices: list[int] = []
        self._pause_asked = False
        self._pause_declined = False
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict) or raw.get("day") != self._day:
            return  # yesterday's totals stay in the file until today's first write
        used = raw.get("used_s")
        if isinstance(used, (int, float)) and used >= 0:
            self._used_s = float(used)
        notices = raw.get("notices")
        if isinstance(notices, list):
            self._notices = [n for n in notices if isinstance(n, int)]
        self._pause_asked = raw.get("pause_asked") is True
        self._pause_declined = raw.get("pause_declined") is True

    def _save(self) -> None:
        body = json.dumps(
            {
                "day": self._day,
                "used_s": round(self._used_s, 1),
                "notices": self._notices,
                "pause_asked": self._pause_asked,
                "pause_declined": self._pause_declined,
            }
        )
        if len(body) > MAX_FILE_BYTES:  # cannot happen; a guard for a corrupt clock
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="usage-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def roll_day(self) -> None:
        """A meter that slept past midnight starts the new day at zero."""
        if today() != self._day:
            self._day = today()
            self._used_s = 0.0
            self._notices = []
            self._pause_asked = False
            self._pause_declined = False

    @property
    def used_s(self) -> float:
        self.roll_day()
        return self._used_s

    def add(self, seconds: float) -> None:
        if seconds <= 0:
            return
        self.roll_day()
        self._used_s += seconds
        self._save()

    def ratio(self) -> float:
        if self.cap_s <= 0:
            return 0.0
        return self.used_s / self.cap_s

    def due_notices(self) -> list[int]:
        """Notice thresholds reached but not yet shown (10, 20, 30, 40%)."""
        pct = self.ratio() * 100.0
        due = [s for s in NOTICE_STEPS if pct >= s and s not in self._notices]
        self._notices.extend(due)
        if due:
            self._save()
        return due

    def pause_needed(self) -> bool:
        """True once per day: at or past 50% with no ask recorded yet."""
        if self._pause_asked:
            return False
        if self.ratio() * 100.0 >= PAUSE_AT_PCT:
            return True
        return False

    def mark_pause_asked(self) -> None:
        self._pause_asked = True
        self._save()

    def pause_declined(self) -> bool:
        """True for the rest of the day once the user (or a timeout) said no:
        the gate refuses without asking again — never a nag, never silent work."""
        return self._pause_declined

    def mark_pause_declined(self) -> None:
        self._pause_declined = True
        self._save()

    def exhausted(self) -> bool:
        return self.cap_s > 0 and self.used_s >= self.cap_s

    def minutes_left(self) -> float:
        return max(0.0, (self.cap_s - self.used_s) / 60.0)
