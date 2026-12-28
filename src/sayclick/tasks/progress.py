"""Session-only planner telemetry. A screen response is never a completion verdict."""

from collections import OrderedDict


def progress(planner):
    timings = getattr(planner, "timings", ())
    return {
        "turn": getattr(planner, "current_turn", 0),
        "coordinate_space": getattr(planner, "space", None),
        "lines_processed": len(timings),
        "screen_responses": sum(x.app_response_t is not None for x in timings),
    }


class ProgressHistory:
    """One event-loop owner. Keep scalars only, never planner or command objects."""

    def __init__(self):
        self.entries = OrderedDict()

    def restart(self, key):
        self.entries.pop(key, None)

    def finish(self, key, planner, status):
        self.restart(key)
        self.entries[key] = (progress(planner), status)
        if len(self.entries) > 64:
            self.entries.popitem(last=False)

    def describe(self, row, active=None):
        saved, status = self.entries.get(row["task_id"], (None, None))
        if active is not None:
            row["progress"] = progress(active)
        elif saved is not None:
            row["progress"] = saved.copy()
        if row["state"] == "stopped":
            phase = "failed" if status and status not in {"cancelled", "stopped", "killed"} else "stopped"
        elif row["state"] == "done":
            phase = "waiting_for_user" if row["outcome"] == "needs_input" else "completed"
        elif row["state"] == "active":
            phase = "paused" if row.get("paused") else getattr(active, "phase", "understanding")
        else:
            phase = "idle"
        row["phase"] = phase
