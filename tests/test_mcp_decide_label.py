"""An MCP `decide` sends the newest frames to the decider's model, so the menu
bar must not read idle meanwhile (#108 review note): the session shows
Thinking for the call and goes back to Listening, and a running task keeps
its own label."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from sayclick.config import Config
from sayclick.server.session import Session
from sayclick.types import Frame

QUESTION = {"name": "q", "kind": "predicate", "instructions": "Is a dialog open?"}


def session(cfg):
    """A local session with a fake capture and one frame: no real screen
    capture, so the result does not depend on the screen or on test order."""
    s = Session(cfg)
    s.capture = SimpleNamespace(stop=Mock())
    s.ring.push(Frame(b"\xff\xd8jpeg", 64, 40, s.clock.now()))
    return s


def labels(session):
    return [c.kwargs["label"] for c in session.emit.await_args_list if c.args == ("computer.label.updated",)]


def test_decide_shows_thinking_then_listening():
    async def run():
        s = session(Config(decider="fake"))
        s.emit = AsyncMock()
        try:
            answers = await s.call("decide", questions=[QUESTION])
            assert answers and answers[0]["name"] == "q"
            assert labels(s) == ["Thinking", "Listening"] and s.status == "Listening"
        finally:
            await s.close()

    asyncio.run(run())


def test_decide_during_a_task_keeps_the_task_label():
    async def run():
        s = session(Config(decider="fake"))
        s.emit = AsyncMock()
        s.status = "Working"
        try:
            await s.call("decide", questions=[QUESTION])
            assert labels(s) == [] and s.status == "Working"
        finally:
            await s.close()

    asyncio.run(run())


def test_a_failed_decide_still_goes_back_to_listening():
    async def run():
        s = session(Config(decider="fake"))
        s.emit = AsyncMock()
        try:
            try:
                await s.call("decide", questions=[{"name": "q"}])  # malformed: no kind
            except TypeError:
                pass
            assert s.status == "Listening"
        finally:
            await s.close()

    asyncio.run(run())


def test_observe_reports_geometry_and_clears_stale_app():
    import json

    async def run():
        s = session(Config(decider="local"))
        try:
            await s.receive(json.dumps({"type": "client.state", "data": {"frontmost_app": "Safari"}}))
            s.state_t -= 5  # the client only reports changes, even on quiet screens
            got = await s.call("observe")
            assert got["state_age_ms"] >= 5000
            assert (got["width"], got["height"]) == (64, 40)
            assert got["frame_age_ms"] >= 0 and got["frontmost_app"] == "Safari"
            await s.receive(json.dumps({"type": "client.state", "data": {}}))
            assert (await s.call("observe"))["frontmost_app"] is None
            (answer,) = await s.call("decide", questions=[QUESTION])
            assert answer["status"] == "unsupported" and answer["probability"] is None
        finally:
            await s.close()

    asyncio.run(run())


def test_planner_cursor_tracks_cropped_window_instead_of_frozen_global_hint():
    async def run():
        s = session(Config(provider="fake:demo", decider="local"))
        try:
            s.state["pointer"] = {"x": -250, "y": 100}
            b = s.brain(planning=True)
            f = Frame(b"jpeg", 800, 400, 0, meta={"region": [-450, 50, 400, 200]})
            assert b._cursor_px(f) == (400, 100)
            assert not any("pointer" in h for h in b.hints)
            s.state["pointer"] = {"x": -350, "y": 200}
            assert b._cursor_px(f) == (200, 300)
            s.state["pointer"] = {"x": 80, "y": 70}
            assert b._cursor_px(f) is None
        finally:
            await s.close()

    asyncio.run(run())
