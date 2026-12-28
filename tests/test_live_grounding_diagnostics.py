"""Focused grounding and delegation checks; no screen capture or API credentials."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sayclick.live.agent import LiveAgent
from sayclick.live.resolve import GroundingUnavailable, Resolver, match_ax


def button(title, x=0, **extra):
    return dict(role="AXButton", title=title, x=x, y=10, w=50, h=20, **extra)


def test_ax_rejects_partial_wrong_role_and_ambiguous_names():
    assert match_ax("Gmail compose button", [button("Compose"), button("Gmail")]) is None
    assert match_ax("Gmail button", [dict(button("Gmail"), role="AXLink")]) is None
    assert match_ax("Gmail button", [button("Gmail"), button("Gmail", x=100)]) is None
    assert match_ax("Gmail button", [button("Gmail"), button("Gmail", x=100, layer=True)])[0]["x"] == 100
    assert match_ax("खोज button", [button("खोज")])[0]["title"] == "खोज"


def test_ax_failure_falls_back_and_provider_error_is_not_a_miss():
    async def run():
        frame = SimpleNamespace(width=32, height=24)
        grounder = SimpleNamespace(name="fixture", locate=AsyncMock(return_value=(4, 5)))
        resolver = Resolver(AsyncMock(side_effect=RuntimeError("AX failure")), grounder, lambda: frame)
        found = await resolver.find("Gmail")
        assert (found.x, found.y) == (4, 5)
        grounder.locate.return_value = (32, 5)
        assert await resolver.find("Gmail") is None
        grounder.locate.side_effect = RuntimeError("private error payload")
        try:
            await resolver.find("Gmail")
        except GroundingUnavailable as exc:
            assert "API key" in str(exc) and "private" not in str(exc)
        else:
            raise AssertionError("provider failure treated as not found")

    asyncio.run(run())


def test_configured_unavailable_grounder_reports_error_but_ax_still_works():
    async def run():
        query = AsyncMock(return_value=[button("Gmail")])
        resolver = Resolver(query, None, lambda: None)
        resolver.grounder_error = "configured vision grounder is unavailable"
        assert (await resolver.find("Gmail", wait_s=0)).via == "ax"
        try:
            await resolver.find("Calendar", wait_s=0)
        except GroundingUnavailable:
            pass
        else:
            raise AssertionError("missing configured grounder was hidden")

    asyncio.run(run())


def test_steer_uses_only_new_final_user_words():
    async def run():
        s = SimpleNamespace(current=7, steer=AsyncMock(return_value=True))
        agent = SimpleNamespace(
            s=s,
            delegated_task_id=7,
            final_user_text="Actually, use Safari",
            user_utterance=3,
            delegate_started_utterance=2,
            last_steered_utterance=0,
        )
        assert (await LiveAgent.tool_task(agent, "steer", "model generated instruction"))["ok"]
        s.steer.assert_awaited_once_with("Actually, use Safari")
        assert not (await LiveAgent.tool_task(agent, "steer"))["ok"]
        s.current = 8
        agent.user_utterance = 4
        assert not (await LiveAgent.tool_task(agent, "steer"))["ok"]
        assert s.steer.await_count == 1

    asyncio.run(run())
