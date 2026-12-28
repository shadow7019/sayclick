"""Focused tests for Live verification routing (no network or keys)."""

from types import SimpleNamespace
from unittest.mock import patch

from sayclick.live.verify import can_see, choose_verifier


def cfg(grounder="gemini-computer-use:chosen", provider="nim:planner", key=True):
    return SimpleNamespace(grounder=grounder, provider=provider, api_key=lambda _: "dummy" if key else None)


def test_vision_decider_preserved():
    vision = SimpleNamespace()
    with patch("sayclick.live.verify.get_decider") as make:
        assert choose_verifier(vision, cfg(), "gemini-live:model", object()) is vision
        make.assert_not_called()


def test_offline_and_text_only_not_visual():
    assert not can_see(None)
    assert not can_see(SimpleNamespace(offline=True))
    assert not can_see(SimpleNamespace(text_only=True))
    assert not can_see(SimpleNamespace(provider=SimpleNamespace(supports_images=False)))


def test_gemini_same_model_not_safety_replacement():
    local = SimpleNamespace(offline=True)
    config = cfg()
    with patch("sayclick.live.verify.get_decider", return_value=SimpleNamespace()) as make:
        assert choose_verifier(local, config, "gemini-live:model", object()) is make.return_value
        make.assert_called_once_with("structured:gemini:chosen", config)
        assert local.offline


def test_no_new_recipient_key_or_ax_only():
    local = SimpleNamespace(offline=True)
    with patch("sayclick.live.verify.get_decider") as make:
        assert choose_verifier(local, cfg(), "openai-realtime:model", object()) is None
        assert choose_verifier(local, cfg(key=False), "gemini-live:model", object()) is None
        assert choose_verifier(local, cfg(grounder=""), "gemini-live:model", None) is None
        assert choose_verifier(local, cfg(), "gemini-live:model", None) is None
        make.assert_not_called()


def test_exact_nim_planner_and_grounder():
    config = cfg(grounder="nim:vision", provider="nim:vision")
    with patch("sayclick.live.verify.get_decider", return_value=SimpleNamespace()) as make:
        assert (
            choose_verifier(SimpleNamespace(text_only=True), config, "gemini-live:model", object()) is make.return_value
        )
        make.assert_called_once_with("structured:nim:vision", config)


def test_adapter_error_does_not_disable_live():
    with patch("sayclick.live.verify.get_decider", side_effect=ValueError("bad config")):
        assert choose_verifier(SimpleNamespace(offline=True), cfg(), "gemini-live:model", object()) is None
