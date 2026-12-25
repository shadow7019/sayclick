"""The user's standing instructions (config `instructions`), Skydive's
Custom Instructions: one context line in every task, sanitized, and never
above the safety rules."""
import pytest

from sayclick.brain.prompt import build_context
from sayclick.config import Config, ConfigError, load_config
from sayclick.types import Frame


def frame() -> Frame:
    return Frame(b"\xff\xd8jpeg", 100, 100, 0.0)


def ctx(**kwargs):
    return build_context(
        task="open Notes",
        frame=frame(),
        turn=1,
        max_turns=6,
        held="none",
        confirmed=[],
        feedback=[],
        **kwargs,
    )


def test_instructions_render_as_a_standing_line():
    text = ctx(instructions="Use Apple Mail for email")
    assert "The user's standing instructions: Use Apple Mail for email" in text
    assert "never override" in text and "confirmation" in text


def test_no_instructions_no_line():
    assert "standing instructions" not in ctx()


def test_instructions_are_sanitized_like_an_app_note():
    # One plain line: code fences, heading markers and newlines are stripped,
    # so the text can only read as the user's own words (app_notes.plain_note).
    text = ctx(instructions='```\n# Step 1\nmail first, then calendar\n```')
    line = next(l for l in text.splitlines() if "standing instructions" in l)
    assert "```" not in line and "#" not in line and "mail first, then calendar" in line


def test_config_loads_instructions_and_caps(tmp_path):
    cfg = load_config(overrides={"instructions": "Use Firefox"})
    assert cfg.instructions == "Use Firefox"
    with pytest.raises(ConfigError):
        load_config(overrides={"instructions": "x" * 2001})


def test_config_rejects_negative_daily_minutes():
    with pytest.raises(ConfigError):
        load_config(overrides={"daily_minutes": -5.0})
    assert load_config(overrides={"daily_minutes": 45.0}).daily_minutes == 45.0
