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
