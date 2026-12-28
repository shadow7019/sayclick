"""No real input or hosted model. A recording backend receives all actions."""

import asyncio

from sayclick.brain.loop import continuation_requested
from sayclick.decide.local import LocalDecider
from sayclick.providers.base import ProviderError
from test_brain import _clicks, _live, _screen_moves_after_each_action
from test_unreadable_reply_retry import Planner


def reviewed(script, *, changed=True):
    brain, model, backend, _ = _live(script, max_turns=len(script))
    brain.decider = LocalDecider()
    if changed:
        _screen_moves_after_each_action(brain)
    outcome = asyncio.run(brain.run("Select the requested option"))
    return outcome, model, backend


def test_claim_repeated_after_wrong_selection_is_not_proof():
    result, model, backend = reviewed(['click 10 10\ndone "D"\n', 'done "D"\n'])
    assert result.status == "unverified"
    assert len(model.calls) == 2 and _clicks(backend) == 1


def test_stale_screen_cannot_verify_even_with_claim():
    result, _, _ = reviewed(['click 10 10\ndone "D"\n', 'done "Verified: D selected"\n'], changed=False)
    assert result.status == "unverified"


def test_correction_needs_its_own_review():
    result, model, backend = reviewed(
        [
            'click 10 10\ndone "D"\n',
            'click 20 20\ndone "D"\n',
            'done "Verified: D selected"\n',
        ]
    )
    assert result.status == "done" and result.summary == "D selected"
    assert len(model.calls) == 3 and _clicks(backend) == 2
    assert result.verified_p is None


def test_batch_38_changed_pages_and_review():
    assert continuation_requested("Complete all 38 items")
    brain, _, backend, _ = _live(
        ["click 90 90\n"] * 38 + ['done "finished"\n', 'done "Verified: 38 complete"\n'], max_turns=40
    )
    brain.decider = LocalDecider()
    _screen_moves_after_each_action(brain)
    result = asyncio.run(brain.run("Complete all 38 items"))
    assert result.status == "done" and _clicks(backend) == 38


def test_quota_after_dispatch_never_replays():
    brain, _, backend, _ = _live("")
    brain.provider = Planner(["click 10 10\n", ProviderError("quota exhausted", status=429)])
    alternate = brain.quota_fallback = Planner("click 10 10\n")
    result = asyncio.run(brain.run("Click once"))
    assert result.status == "error" and not alternate.calls
    assert _clicks(backend) <= 1


def test_quota_before_dispatch_keeps_progress():
    brain, _, backend, _ = _live("", early_done_threshold=None)
    brain.provider = Planner("click 10 10\n", ProviderError("quota exhausted", status=429))
    alternate = brain.quota_fallback = Planner('done "finished"\n')
    _screen_moves_after_each_action(brain)
    asyncio.run(brain.run("Click once"))
    assert _clicks(backend) == 1 and alternate.calls
    assert "click 10 10" in alternate.calls[0]["messages"][1].content


def test_empty_batch_does_not_consume_entire_time_budget():
    brain, _, backend, _ = _live("unusable reply\n", max_turns=5)
    result = asyncio.run(brain.run("Complete all 38 items"))
    assert result.status == "stuck" and result.turns == 3
    assert _clicks(backend) == 0


def test_idle_batch_stops_before_spending_remaining_calls():
    brain, _, _, _ = _live("wait 100\n", max_turns=8)
    result = asyncio.run(brain.run("Complete the first 3 items"))
    assert result.status == "stuck" and result.turns == 5


def test_explicit_wait_is_preserved():
    brain, _, _, _ = _live("wait 100\n", max_turns=6)
    result = asyncio.run(brain.run("Wait for all 3 items to load"))
    assert result.status == "max_turns"


def test_quota_message_omits_provider_payload():
    brain, _, _, _ = _live("")
    brain.provider = Planner(ProviderError("HTTP 429 quota exhausted private-detail", status=429))
    result = asyncio.run(brain.run("Click once"))
    assert "quota exhausted" in result.error and "private-detail" not in result.error


def test_batch_stops_when_different_clicks_leave_screen_unchanged():
    script = [f"click {100 * i} 100\n" for i in range(1, 8)]
    brain, model, backend, _ = _live(script, max_turns=7)
    result = asyncio.run(brain.run("Complete all 38 items"))
    assert result.status == "stuck" and "visible screen change" in result.stuck_reason
    assert len(model.calls) == _clicks(backend) == 5


def test_changing_screen_allows_long_batch():
    script = [f"click {100 * i} 100\n" for i in range(1, 8)]
    brain, _, backend, _ = _live(script, max_turns=7)
    _screen_moves_after_each_action(brain)
    result = asyncio.run(brain.run("Complete all 38 items"))
    assert result.status == "max_turns" and _clicks(backend) == 7


def test_old_selection_claim_cannot_verify_a_new_page():
    brain, _, backend, _ = _live(['click 10 10\ndone "D"\n', 'done "Verified: D selected"\n'], max_turns=2)
    brain.decider = LocalDecider()
    _screen_moves_after_each_action(brain, change_on_done=True)
    result = asyncio.run(brain.run("Select the requested option"))
    assert result.status == "unverified" and _clicks(backend) == 1
