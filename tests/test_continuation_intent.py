"""Focused checks for explicit batch intent and non-action acknowledgments."""

from sayclick.brain.loop import acknowledgment_only, continuation_requested


def test_continuation_intent():
    for request in (
        "Answer every question",
        "Do all remaining items",
        "Don't stop until you are asked to",
        "Keep going until I say stop",
        "Complete each step",
    ):
        assert continuation_requested(request)
    assert not continuation_requested("Open Settings")
    assert not continuation_requested("What is the answer to this question?")


def test_acknowledgments_are_not_genuine_blockers():
    for reply in ("Okay", "Okay, understood.", "Got it!", "Continuing"):
        assert acknowledgment_only(reply)
    for reply in ("What should I select?", "I cannot find the next button.", "Okay, which app?"):
        assert not acknowledgment_only(reply)


def test_batch_checks_every_item_before_accepting_completion():
    import asyncio

    from sayclick.decide.fake import FakeDecider
    from test_brain import _clicks, _live, _screen_moves_after_each_action

    brain, provider, backend, _ = _live(
        [
            'click 10 10\ndone "first item answered"\n',
            'click 20 20\ndone "second item answered"\n',
            'done "all items answered"\n',
        ],
        decider=FakeDecider({"risk": 0, "step_done": 0.95}),
        max_turns=5,
    )
    _screen_moves_after_each_action(brain)
    result = asyncio.run(brain.run("Answer every question"))
    assert result.status == "done" and result.turns == 3
    assert _clicks(backend) == 2 and len(provider.calls) == 3


def test_acknowledgment_does_not_end_action_request():
    import asyncio

    from sayclick.decide.fake import FakeDecider
    from test_brain import _clicks, _live, _screen_moves_after_each_action

    brain, _, backend, _ = _live(
        ['say "Okay, understood."\n', 'click 10 10\ndone "opened"\n'],
        decider=FakeDecider({"risk": 0, "step_done": 0.95}),
        early_done_threshold=None,
        max_turns=4,
    )
    _screen_moves_after_each_action(brain)
    result = asyncio.run(brain.run("Open the visible button"))
    assert result.status == "done" and _clicks(backend) == 1


def test_repeated_acknowledgments_report_stuck_not_a_fake_question():
    import asyncio

    from test_brain import _live

    brain, _, _, _ = _live('say "Okay."\n', max_turns=4)
    result = asyncio.run(brain.run("Open the visible button"))
    assert result.status == "stuck" and "acknowledgment" in result.stuck_reason


def test_real_question_still_yields_to_user():
    import asyncio

    from test_brain import _live

    brain, _, _, _ = _live('say "Which window should I use?"\n', max_turns=4)
    result = asyncio.run(brain.run("Answer every question"))
    assert result.status == "asked" and result.turns == 1
