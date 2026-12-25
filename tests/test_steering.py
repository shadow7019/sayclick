"""Steering (Skydive's "steer it mid-task by talking over it"): the user's
spoken or typed words reach a running task as planner feedback at the next
turn boundary, instead of the old busy refusal. Words the planner never saw
start as the user's next task; a stop word stops; Stop clears the queue."""
import asyncio
import json

import pytest

from sayclick.config import Config
from sayclick.server.session import STEER_MARK, STEER_MAX_CHARS, Session


class Brain:
    """Just the attribute steering touches."""

    def __init__(self):
        self.feedback = []


def busy_session():
    s = Session(Config())
    s.job = asyncio.Future()  # a planner task that runs for the whole test
    b = Brain()
    s.planning = b
    return s, b


def release(s):
    if s.job is not None and not s.job.done():
        s.job.set_result(None)
    s.tasks.close()


def test_idle_words_start_a_task_not_steer():
    async def run():
        s = Session(Config())
        try:
            assert await s.steer("hello") is False
            assert s.steering == []
        finally:
            release(s)

    asyncio.run(run())


def test_live_acting_without_a_planner_job_is_not_steered():
    """A Live act batch holds the turn with no planner task behind it: no
    steering (and nothing to drain the words into)."""

    async def run():
        s = Session(Config())
        try:
            s.acting = True
            assert await s.steer("hello") is False
            assert s.steering == []
        finally:
            release(s)

    asyncio.run(run())


def test_typed_text_while_a_task_runs_steers_it():
    async def run():
        s, b = busy_session()
        try:
            await s.receive(json.dumps({"type": "input.text.append", "data": {"text": "keep the bar chart"}}))
            assert len(b.feedback) == 1
            assert STEER_MARK in b.feedback[0] and "keep the bar chart" in b.feedback[0]
            assert "confirm" in b.feedback[0]  # safety stays first, in words
            assert [line for _, line in s.steering] == ["keep the bar chart"]
        finally:
            release(s)

    asyncio.run(run())


def test_speech_while_a_task_runs_steers_it():
    async def run():
        s, b = busy_session()
        try:
            await s.listen(b"", transcript="put the legend on the right")
            assert len(b.feedback) == 1 and "put the legend on the right" in b.feedback[0]
            assert len(s.steering) == 1
        finally:
            release(s)

    asyncio.run(run())


def test_stop_word_mid_task_stops_instead_of_steering():
    async def run():
        s, b = busy_session()
        stops = []
        try:
            async def fake_stop(notify=True):
                stops.append("stopped")
            s.stop = fake_stop
            assert await s.steer("stop") is True  # a bare stop word, as speech hears it
            assert stops == ["stopped"] and b.feedback == [] and s.steering == []
        finally:
            release(s)

    asyncio.run(run())


def test_stop_clears_queued_steering():
    async def run():
        s, b = busy_session()
        try:
            await s.steer("keep the bar chart")
            assert s.steering
            await s.stop()
            assert s.steering == []
        finally:
            release(s)

    asyncio.run(run())


def test_steer_line_is_flat_and_capped():
    async def run():
        s, b = busy_session()
        try:
            await s.steer("one\ntwo\r\nthree " + "x" * 600)
            line = s.steering[0][1]
            assert len(line) <= STEER_MAX_CHARS and "\n" not in line and "\r" not in line
            assert line.startswith("one two three")
        finally:
            release(s)

    asyncio.run(run())


def test_blank_words_are_not_steering():
    async def run():
        s, b = busy_session()
        try:
            assert await s.steer("   ") is False
            assert s.steering == [] and b.feedback == []
        finally:
            release(s)

    asyncio.run(run())


def test_drain_starts_only_the_words_the_planner_never_saw():
    async def run():
        s = Session(Config())
        b = Brain()
        seen, unseen = STEER_MARK + "'a'", STEER_MARK + "'b'"
        # A turn that reads feedback clears it: 'a' is gone. 'b' arrived after
        # the last turn, so its tagged line is still there.
        b.feedback = [unseen + " (the user's words mid-task: follow what they changed)"]
        started = []

        async def fake_start(text, user=False, **_):
            started.append((text, user))

        s.start = fake_start
        try:
            await s._drain_steering(b, [(seen, "a"), (unseen, "b")])
            assert started == [("b", True)]
        finally:
            release(s)

    asyncio.run(run())


def test_drain_resteers_when_another_task_took_the_turn():
    async def run():
        s, busy = busy_session()
        try:
            b = Brain()
            b.feedback = [STEER_MARK + "'a' (the user's words mid-task)"]
            steered = []
            s.planning = busy

            async def fake_steer(text):
                steered.append(text)
                return True

            s.steer = fake_steer
            await s._drain_steering(b, [(STEER_MARK + "'a'", "a")])
            assert steered == ["a"]
        finally:
            release(s)

    asyncio.run(run())
