"""Hands-free opt-in: routine auto, risky always confirms, kill switch."""

import asyncio

from sayclick.commands import parse_line
from sayclick.config import Config, load_config
from sayclick.safety.gate import SafetyGate, Verdict


def _risky_score_verdict():
    return Verdict("confirm", "risk 0.80 >= 0.6", 0.8, 1.0, "decider")


def test_hands_free_off_by_default():
    gate = SafetyGate()
    assert gate.hands_free is False
    assert Config().hands_free is False
    v = gate.ordered_verdict(parse_line("click 100 200"), _risky_score_verdict())
    assert v.action == "confirm"


def test_hands_free_routine_action_runs_automatically():
    gate = SafetyGate(hands_free=True)
    for line in ("click 100 200", 'type "hello"', "scroll 100 200 0 -3", 'open "Notes"'):
        v = gate.ordered_verdict(parse_line(line), _risky_score_verdict())
        assert v.action == "allow", line
        assert "hands-free" in v.reason


def test_hands_free_risky_actions_still_confirm():
    gate = SafetyGate(hands_free=True)
    risky = [
        Verdict("confirm", "target is button \"Send\"", 0.2, 1.0, "decider"),
        Verdict("confirm", "target is button \"Delete selected\"", 0.2, 1.0, "decider"),
        Verdict("confirm", "target is button \"Submit\"", 0.2, 1.0, "decider"),
        Verdict("confirm", "deletes: cmd+delete"),
        Verdict("confirm", "sends: cmd+return"),
        Verdict("confirm", "multiline text presses Return"),
        Verdict("confirm", "the focused element is unknown"),
        Verdict("confirm", "always asks: payment: button \"Pay now\"", force=True),
        Verdict("confirm", "always asks: credentials: password field", force=True),
        Verdict("confirm", "no usable risk score: decider (malformed reply)"),
    ]
    for verdict in risky:
        v = gate.ordered_verdict(parse_line("click 100 200"), verdict)
        assert v.action == "confirm", verdict.reason


def test_hands_free_deny_still_denies():
    gate = SafetyGate(hands_free=True)
    v = gate.ordered_verdict(parse_line('type "x"'), Verdict("deny", "dangerous shell text"))
    assert v.action == "deny"


def test_hands_free_kill_switch_restores_confirmations():
    gate = SafetyGate(hands_free=True)
    assert gate.ordered_verdict(parse_line("click 1 2"), _risky_score_verdict()).action == "allow"
    gate.set_hands_free(False)
    assert gate.ordered_verdict(parse_line("click 1 2"), _risky_score_verdict()).action == "confirm"
    gate.set_hands_free(True)
    assert gate.ordered_verdict(parse_line("click 1 2"), _risky_score_verdict()).action == "allow"


def test_hands_free_end_to_end_assess_floor_asks_score_allows():
    # A Send button (floor) asks even hands-free; a plain click the decider
    # scores high runs. LocalDecider fallback: no decider configured.
    gate = SafetyGate(hands_free=True, live=False)
    send = asyncio.run(
        gate.check(parse_line("click 100 200"))
    )
    assert send.action in ("allow", "confirm")  # no target known: score decides
    v = asyncio.run(
        gate.assess(parse_line("click 100 200"), under='button "Send"')
    )
    assert gate.ordered_verdict(parse_line("click 100 200"), v).action == "confirm"


def test_hands_free_persistence_config(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text("hands_free = true\n")
    monkeypatch.delenv("SAYCLICK_HANDS_FREE", raising=False)
    assert load_config(str(cfg_file)).hands_free is True
    cfg_file.write_text("hands_free = false\n")
    assert load_config(str(cfg_file)).hands_free is False


def test_hands_free_env_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv("SAYCLICK_HANDS_FREE", "1")
    (tmp_path / "empty.toml").write_text("")
    assert load_config(str(tmp_path / "empty.toml")).hands_free is True


def test_cwd_config_cannot_enable_hands_free(tmp_path, monkeypatch):
    # A cloned repo's ./sayclick.toml must not opt the user in.
    (tmp_path / "sayclick.toml").write_text("hands_free = true\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SAYCLICK_HANDS_FREE", raising=False)
    assert load_config().hands_free is False
