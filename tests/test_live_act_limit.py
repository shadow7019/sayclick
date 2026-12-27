"""A Live act call over the line limit is refused whole: it never runs a prefix
and then reports success. Contributed by jiangjiangshishi123 (public #1118)."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sayclick.capture.ring import FrameRing
from sayclick.clock import SessionClock
from sayclick.live.agent import ACT_LINE_LIMIT, TOOLS, LiveAgent
from sayclick.live.base import LiveEvent
from sayclick.live.fake import FakeLiveBackend


def recording_agent():
    """An agent whose session records every line sent and every turn taken."""
    act = AsyncMock(return_value=["press tab (ok)"])
    turns: list[str] = []

    @contextmanager
    def live_turn():
        turns.append("taken")
        yield True

    session = SimpleNamespace(ring=FrameRing(), clock=SessionClock(), live_act=act, live_turn=live_turn)
    agent = LiveAgent(session, FakeLiveBackend(), None, None)
    resolve = AsyncMock(side_effect=lambda line: (line, None))
    agent._resolve_line = resolve
    return agent, act, turns, resolve


def test_the_limit_is_twelve_and_the_model_is_told():
    assert ACT_LINE_LIMIT == 12
    act = next(t for t in TOOLS if t.name == "act")
    assert f"at most {ACT_LINE_LIMIT}" in act.parameters["properties"]["lines"]["description"]


@pytest.mark.parametrize("multiline", [False, True])
@pytest.mark.parametrize("count", [13, 20])
def test_oversized_act_is_refused_before_any_line_is_sent(count, multiline):
    # Condition 1: no turn taken, no target looked up, nothing reaches the screen.
    agent, act, turns, resolve = recording_agent()
    lines = ["press tab"] * count
    result = asyncio.run(agent.tool_act("\n\n".join(lines) if multiline else lines))
    assert result["ok"] is False and result["done"] == []
    assert turns == []
    resolve.assert_not_awaited()
    act.assert_not_awaited()


@pytest.mark.parametrize("count", [13, 20])
def test_oversized_act_refusal_says_how_many_lines_are_allowed(count):
    # Condition 2: the refusal names the limit, not the size of the request.
    agent, _act, _turns, _resolve = recording_agent()
    result = asyncio.run(agent.tool_act(["press tab"] * count))
    assert result["error"] == f"act accepts at most {ACT_LINE_LIMIT} lines. No lines ran."
    assert str(count) not in result["error"]


@pytest.mark.parametrize("multiline", [False, True])
def test_a_batch_at_the_limit_runs_every_line(multiline):
    agent, act, turns, _resolve = recording_agent()
    lines = ["press tab"] * ACT_LINE_LIMIT
    result = asyncio.run(agent.tool_act("\n\n".join(lines) if multiline else lines))
    assert result == {"ok": True, "done": ["press tab (ok)"] * ACT_LINE_LIMIT}
    assert act.await_count == ACT_LINE_LIMIT
    assert turns == ["taken"]


def test_redelivered_oversized_call_never_runs_a_prefix():
    async def run():
        agent, act, turns, _resolve = recording_agent()
        event = LiveEvent("tool_call", name="act", call_id="a", args={"lines": ["press tab"] * 13})
        await agent._on_event(event)
        await asyncio.gather(*list(agent.tasks))
        await agent._on_event(event)
        await asyncio.gather(*list(agent.tasks))
        first, retry = agent.backend.results
        assert first == retry and not first[1]["ok"] and first[1]["done"] == []
        act.assert_not_awaited()
        assert turns == []
        corrected = await agent.tool_act(["press tab"])
        assert corrected["ok"]
        act.assert_awaited_once_with(["press tab"])

    asyncio.run(run())


def test_waiting_for_a_reply_does_not_extend_the_checked_batch():
    agent, act, _turns, _resolve = recording_agent()
    lines = ["press tab"] * ACT_LINE_LIMIT

    async def acknowledge(_):
        lines.append("press right")
        return ["press tab (ok)"]

    act.side_effect = acknowledge
    reply = asyncio.run(agent.tool_act(lines))
    assert reply["ok"] and len(reply["done"]) == act.await_count == ACT_LINE_LIMIT


def test_failed_batch_reports_progress_and_refuses_replay_of_successful_prefix():
    agent, act, _turns, resolve = recording_agent()
    batch = ['type "hello"', 'click @"missing button"', "press enter"]
    resolve.side_effect = lambda line: (None, "could not find button") if "missing" in line else (line, None)

    async def run():
        first = await agent.tool_act(batch)
        assert not first["ok"] and first["completed_lines"] == 1
        assert first["failed_line"] == 2 and first["remaining_lines"] == 1
        assert act.await_count == 1
        replay = await agent.tool_act(batch)
        assert not replay["ok"] and replay["already_completed_lines"] == 1
        assert act.await_count == 1
        resolve.side_effect = lambda line: (line, None)
        assert (await agent.tool_act(batch[1:]))["ok"]
        assert act.await_count == 3

    asyncio.run(run())


def test_two_failed_target_lookups_then_block_until_new_user_turn():
    agent, act, _turns, resolve = recording_agent()
    resolve.side_effect = lambda line: (None, "not found")
    agent.s.emit = AsyncMock()

    async def run():
        for _ in range(3):
            assert not (await agent.tool_act(['click @"Gmail tab"']))["ok"]
        assert resolve.await_count == 2
        act.assert_not_awaited()
        await agent._on_event(LiveEvent("activity", active=True))
        assert not (await agent.tool_act(['click @"Gmail tab"']))["ok"]
        assert resolve.await_count == 2
        await agent._on_event(LiveEvent("transcript_in", text="Try again", final=True))
        resolve.side_effect = lambda line: (line, None)
        assert (await agent.tool_act(['click @"Gmail tab"']))["ok"]

    asyncio.run(run())


def test_unknown_acknowledgement_is_not_retried():
    agent, act, _turns, _resolve = recording_agent()
    act.side_effect = TimeoutError("client did not acknowledge")

    async def run():
        first = await agent.tool_act(['type "one copy"'])
        assert not first["ok"] and "uncertain" in first["error"]
        second = await agent.tool_act(['type "one copy"'])
        assert not second["ok"] and "uncertain" in second["error"]
        assert act.await_count == 1

    asyncio.run(run())


def test_new_user_turn_stops_remaining_old_batch_lines():
    agent, act, _turns, _resolve = recording_agent()
    agent.s.emit = AsyncMock()

    async def act_and_interrupt(_):
        await agent._on_event(LiveEvent("activity", active=True))
        await agent._on_event(LiveEvent("transcript_in", text="instead"))
        return ["press tab (ok)"]

    act.side_effect = act_and_interrupt
    result = asyncio.run(agent.tool_act(["press tab", 'type "old instruction"']))
    assert not result["ok"] and result["completed_lines"] == 1
    assert act.await_count == 1
