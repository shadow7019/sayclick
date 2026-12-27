"""A run that stops only because its turn budget ran out continues on a
fresh brain with the same request: a long task — an assessment with many
questions — keeps going instead of stopping to wait for the user."""

import asyncio

from sayclick.brain.loop import RunResult
from sayclick.config import Config
from sayclick.server.session import Session


class _FakeBrain:
    def __init__(self, status, hints=()):
        self.status = status
        self.hints = list(hints)
        self.private_hints = []
        self.requests = []

    async def run(self, request):
        self.requests.append(request)
        return RunResult(self.status)


def _session(max_continuations=2):
    s = Session(Config(provider="fake:demo", max_continuations=max_continuations))
    return s


def test_continues_on_max_turns_then_stops_on_done():
    async def run():
        s = _session()
        try:
            first, second, third = (
                _FakeBrain("max_turns", hints=["state hint"]),
                _FakeBrain("max_turns"),
                _FakeBrain("done"),
            )
            queue = [second, third]
            s.brain = lambda planning=True: queue.pop(0)
            result, b = await s._run_and_continue(first, "take the assessment")
            assert result.status == "done" and b is third
            # The same request every run, and the screen-now hint carried.
            for br in (first, second, third):
                assert br.requests == ["take the assessment"]
            assert "state hint" in second.hints and "state hint" in third.hints
            assert any("turn limit" in h for h in second.hints)
        finally:
            s.tasks.close()

    asyncio.run(run())


def test_continuation_is_bounded_by_max_continuations():
    async def run():
        s = _session(max_continuations=2)
        try:
            brains = [_FakeBrain("max_turns") for _ in range(10)]
            queue = brains[1:]
            s.brain = lambda planning=True: queue.pop(0)
            result, b = await s._run_and_continue(brains[0], "long task")
            assert result.status == "max_turns"
            assert b is brains[2]  # 1 + max_continuations runs, no more
            assert queue == brains[3:]
        finally:
            s.tasks.close()

    asyncio.run(run())


def test_no_continuation_for_other_statuses():
    """A stopped, refused or errored run ends: only max_turns continues."""

    async def run():
        s = _session()
        try:
            for status in ("done", "stopped", "stuck", "error", "timeout", "unverified", "asked"):
                first = _FakeBrain(status)
                s.brain = lambda planning=True: (_ for _ in ()).throw(AssertionError("no new brain"))
                result, b = await s._run_and_continue(first, "task")
                assert result.status == status and b is first
                assert first.requests == ["task"]
        finally:
            s.tasks.close()

    asyncio.run(run())


def test_zero_continuations_means_never_continue():
    async def run():
        s = _session(max_continuations=0)
        try:
            first = _FakeBrain("max_turns")
            s.brain = lambda planning=True: (_ for _ in ()).throw(AssertionError("no new brain"))
            result, b = await s._run_and_continue(first, "task")
            assert result.status == "max_turns" and b is first
        finally:
            s.tasks.close()

    asyncio.run(run())
