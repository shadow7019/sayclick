"""Local-only JSONL log of timings and events. Nothing ever leaves the machine.

One file per session under `runs/`. Each line is a JSON object with `t`
(session seconds), `type` and fields. Frames are not stored, only their
sizes and timestamps. Typed text is never stored: every string goes through
typed_text.scrub, which keeps only its length and a kind
(`[typed 12 chars: password]`). The logs still hold what you asked, what the
model said and the names of what it acted on, so they stay owner-only.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from codecs import BOM_UTF8
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .clock import SessionClock
from .typed_text import scrub, scrub_obj


class Telemetry:
    def __init__(self, runs_dir: str | Path, clock: SessionClock, session_id: str | None = None, enabled: bool = True):
        self.clock = clock
        self.session_id = session_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.enabled = enabled
        self.path: Path | None = None
        self._fh = None
        if enabled:
            d = Path(runs_dir)
            # Requests and model replies land here: a new runs dir and every log are owner-only.
            # An existing dir keeps the mode its owner gave it.
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.path = d / f"{self.session_id}.jsonl"
            fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            self._fh = os.fdopen(fd, "a", encoding="utf-8")

    def event(self, type_: str, **fields: Any) -> None:
        if not self._fh:
            return
        rec = {"t": round(self.clock.now(), 4), "type": type_, **scrub_obj(fields)}
        # default: an object (a parsed line) is written as its scrubbed str().
        self._fh.write(json.dumps(rec, default=lambda o: scrub(str(o))) + "\n")
        self._fh.flush()

    def outcome(self, status: str, **fields: Any) -> None:
        """Record a labelled task outcome (success/failure/stopped/...)."""
        self.event("outcome", status=status, label=label_outcome(status), **fields)

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None


class RunRecordError(ValueError):
    def __init__(self, line: int, message: str, *, unterminated: bool = False) -> None:
        super().__init__(f"line {line}: {message}")
        self.unterminated = unterminated


def iter_run(path: str | Path) -> Iterator[dict[str, Any]]:
    """Read events in order, identifying a possibly interrupted final write."""
    path = Path(path)
    if path.exists() and not path.is_file():
        # A device such as /dev/zero, or a FIFO: reading it never ends, so it
        # is not a run log. Reported like any other unreadable record.
        raise RunRecordError(0, "not a regular file")
    with path.open("rb") as fh:
        for lineno, row in enumerate(fh, 1):
            # Windows PowerShell may prepend a BOM to the file, never to each record.
            if lineno == 1:
                row = row.removeprefix(BOM_UTF8)
            if not row.strip():
                continue
            unterminated = not row.endswith(b"\n")
            # Decode each record separately so a partial UTF-8 sequence at EOF
            # does not prevent earlier records from being read.
            try:
                line = row.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise RunRecordError(
                    lineno,
                    "invalid UTF-8",
                    unterminated=unterminated and exc.reason == "unexpected end of data",
                ) from None
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                raise RunRecordError(lineno, "invalid JSON record", unterminated=unterminated) from None
            if not isinstance(record, dict) or not isinstance(record.get("type"), str):
                raise RunRecordError(lineno, "expected an event object with a string type")
            yield record


def read_run(path: str | Path) -> list[dict[str, Any]]:
    return list(iter_run(path))


# --- Labelled outcomes + dataset export (local-only, for fine-tuning) ---

OUTCOME_LABELS = ("success", "failure", "stopped", "needs_input", "unknown")

_STATUS_LABEL = {
    "done": "success",
    "complete": "success",
    "completed": "success",
    "ok": "success",
    "error": "failure",
    "timeout": "failure",
    "max_turns": "failure",
    "stuck": "failure",
    "unverified": "failure",
    "no_change": "failure",
    "stopped": "stopped",
    "asked": "needs_input",
    "needs_input": "needs_input",
}


def label_outcome(status: str | None) -> str:
    """Map a run/task status to a training label. Unknown stays unknown —
    never guess success."""
    return _STATUS_LABEL.get(str(status or "").strip().lower(), "unknown")


def _outcome_record(source: str, event: dict[str, Any]) -> dict[str, Any]:
    status = event.get("status") or event.get("outcome")
    return {
        "source": source,
        "t": event.get("t"),
        "task_id": event.get("task_id"),
        "status": status,
        "label": event.get("label") if event.get("label") in OUTCOME_LABELS else label_outcome(status),
        "summary": event.get("summary"),
        "turns": event.get("turns"),
        "commands": event.get("commands"),
        "error": event.get("error"),
    }


def export_dataset(runs: str | Path | list[str | Path], out: str | Path | None = None) -> list[dict[str, Any]]:
    """Export labelled outcome examples from run logs as JSONL-ready dicts.

    Reads `outcome` events (new) and `run_done` events (older logs, labelled
    from their status). Frames were never stored and typed text was scrubbed
    at write time, so the export inherits that privacy. Writes owner-only
    JSONL to `out` when given; returns the records either way.
    """
    if isinstance(runs, (str, Path)):
        p = Path(runs)
        paths = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    else:
        paths = [Path(r) for r in runs]
    records: list[dict[str, Any]] = []
    for path in paths:
        if not path.is_file():
            continue
        for event in iter_run(path):
            if event.get("type") in ("outcome", "run_done"):
                records.append(_outcome_record(path.name, event))
    if out is not None:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(out, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, default=str) + "\n")
    return records
