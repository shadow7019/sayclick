"""Track failed Live actions within a user turn. Never replay a successful prefix."""

from __future__ import annotations

import hashlib
from collections import deque

from ..navigation import NavigationLedger

MAX_LINE_FAILURES = 2
MAX_TURN_FAILURES = 6


def fingerprint(line: str) -> bytes:
    # Keep only a bounded hash, not typed secrets or screen text.
    return hashlib.sha256(line.strip().encode("utf-8")).digest()


class ActionRecovery:
    def __init__(self) -> None:
        self.failures: dict[bytes, int] = {}
        self.blocked: set[bytes] = set()
        self.partial: deque[tuple[bytes, ...]] = deque(maxlen=16)
        self.total_failures = 0
        self.delegates: dict[bytes, int] = {}
        self.navigation = NavigationLedger()
        self.external = False

    def replay_prefix(self, batch: tuple[str, ...]) -> int:
        """Return the already-run prefix length, only for a failed batch replay."""
        keys = tuple(map(fingerprint, batch))
        return max((len(p) - 1 for p in self.partial if keys[: len(p)] == p), default=0)

    def refusal(self, line: str) -> str | None:
        if self.total_failures >= MAX_TURN_FAILURES:
            return "Too many failed actions in this request; explain the blocker and wait for the user."
        key = fingerprint(line)
        if key in self.blocked:
            return "This action was denied or its outcome is uncertain. Verify the outcome; do not repeat it without a new user request."
        if self.failures.get(key, 0) >= MAX_LINE_FAILURES:
            return "This action already failed twice. Inspect the screen, choose a different approach or report the blocker."
        return None

    def fail(self, batch: tuple[str, ...], index: int, *, retryable: bool) -> None:
        key = fingerprint(batch[index])
        self.total_failures += 1
        self.failures[key] = self.failures.get(key, 0) + 1
        if not retryable:
            self.blocked.add(key)
        if index:
            self.partial.append(tuple(map(fingerprint, batch[: index + 1])))
