"""Usage allowance (usage.py): a daily cap on agent working time.

Skydive meters minutes and warns/pauses/stops; the meter here does the same
against `[config] daily_minutes` (0 = off, the default).
"""

import asyncio

import pytest

from sayclick.config import Config
from sayclick.server.dispatch import SessionBrain
from sayclick.server.session import Session
from sayclick.usage import NOTICE_STEPS, PAUSE_AT_PCT, UsageMeter, today


@pytest.fixture
def meter(tmp_path):
    m = UsageMeter(tmp_path, 60.0)
    m._now = lambda: 0.0
    return m


def test_off_by_default(tmp_path):
    async def run():
        s = Session(Config(data_dir=str(tmp_path)))
        try:
            assert s.usage is None  # no cap set: no meter, nothing tracked
            assert Session(Config(data_dir=str(tmp_path), daily_minutes=0.0)).usage is None
        finally:
            await s.close()

    asyncio.run(run())


def test_meter_on_when_cap_set(tmp_path):
    async def run():
        s = Session(Config(data_dir=str(tmp_path), daily_minutes=30.0))
        try:
            assert s.usage is not None and s.usage.cap_s == 30.0 * 60
        finally:
            await s.close()

    asyncio.run(run())


def test_add_and_persistence(tmp_path):
    m = UsageMeter(tmp_path, 10.0)
    m.add(90.0)
    assert m.used_s == 90.0
    # A new meter (a restarted brain) reads today's total back.
    assert UsageMeter(tmp_path, 10.0).used_s == 90.0
    assert not m.exhausted()
    m.add(10 * 60.0 - 90.0)
    assert m.exhausted() and m.minutes_left() == 0.0


def test_day_rollover_resets(tmp_path, monkeypatch):
    m = UsageMeter(tmp_path, 10.0)
    m.add(600.0)
    assert m.exhausted()
    monkeypatch.setattr("sayclick.usage.today", lambda: "2001-01-02")
    assert m.used_s == 0.0 and not m.exhausted()
    assert not m.pause_needed()


def test_notices_fire_once_each(meter):
    meter.add(meter.cap_s * 0.12)  # 12%: the 10% step is due
    assert meter.due_notices() == [10]
    assert meter.due_notices() == []  # once each
    meter.add(meter.cap_s * 0.35)  # 47%: 20/30/40 all due
    assert meter.due_notices() == [20, 30, 40]
    assert meter.due_notices() == []
    assert NOTICE_STEPS == (10, 20, 30, 40) and PAUSE_AT_PCT == 50.0


def test_pause_needed_only_once(meter):
    meter.add(meter.cap_s * 0.5)
    assert meter.pause_needed()
    meter.mark_pause_asked()
    assert not meter.pause_needed()
    assert UsageMeter(meter.path.parent, 60.0).pause_needed() is False  # survives a restart


def test_gate_lets_a_task_start_under_half(meter):
    meter.add(meter.cap_s * 0.2)

    async def run():
        return await SessionBrain._usage_gate(None, meter, None)

    assert asyncio.run(run()) is None


class _Session:
    """Just what the gate uses: emit, request, label."""

    def __init__(self):
        self.events = []
        self.approved = True
        self.requests = []

    async def emit(self, kind, **data):
        self.events.append((kind, data))

    async def request(self, key, kind, timeout, **data):
        self.requests.append((kind, data))
        return self.approved

    async def label(self, value):
        self.events.append(("label", value))


def test_gate_asks_at_half_and_stops_when_declined(meter):
    meter.add(meter.cap_s * 0.5)
    s = _Session()
    s.approved = False  # the user declines (or the ask times out: request returns None)

    async def run():
        return await SessionBrain._usage_gate(None, meter, s)

    stopped = asyncio.run(run())
    assert stopped is not None and stopped.status == "stopped"
    assert [k for k, _ in s.events if k == "usage.limit"]
    assert s.requests and s.requests[0][0] == "confirm.request"
    assert "50%" in s.requests[0][1]["summary"]
    # The decline is remembered: the next task refuses without asking again.
    events_before = len(s.events)
    stopped2 = asyncio.run(SessionBrain._usage_gate(None, meter, s))
    assert stopped2 is not None and stopped2.summary
    assert len(s.requests) == 1 and len(s.events) == events_before + 1


def test_gate_asking_at_half_and_approved_starts(meter):
    meter.add(meter.cap_s * 0.5)
    s = _Session()
    asyncio.run(SessionBrain._usage_gate(None, meter, s))  # marks the ask
    s.approved = True

    # Already asked once today: a second task starts without another prompt.
    assert asyncio.run(SessionBrain._usage_gate(None, meter, s)) is None


def test_gate_refuses_when_exhausted(meter):
    meter.add(meter.cap_s)
    s = _Session()
    stopped = asyncio.run(SessionBrain._usage_gate(None, meter, s))
    assert stopped is not None and stopped.status == "stopped" and stopped.summary
    assert any(k == "usage.limit" for k, _ in s.events)
    assert not s.requests  # no point asking: nothing is left


def test_notices_after_a_run_are_emitted(meter):
    s = _Session()
    meter.add(meter.cap_s * 0.08)

    async def run():
        meter.add(meter.cap_s * 0.05)  # the run took the total to 13%
        for step in meter.due_notices():
            await s.emit("usage.notice", percent=step, minutes_left=round(meter.minutes_left(), 1))

    asyncio.run(run())
    assert [(k, d["percent"]) for k, d in s.events if k == "usage.notice"] == [("usage.notice", 10)]


def test_today_matches_local_date():
    import datetime

    assert today() == datetime.datetime.now().strftime("%Y-%m-%d")
