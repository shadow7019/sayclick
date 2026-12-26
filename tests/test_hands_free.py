"""Hands-free default: routine auto, risky always confirms, kill switch."""


import asyncio

from sayclick.commands import parse_line
from sayclick.config import Config, load_config
from sayclick.decide.fake import FakeDecider
from sayclick.safety.gate import SafetyGate, Verdict


def _risky_score_verdict():
    return Verdict("confirm", "risk 0.80 >= 0.6", 0.8, 1.0, "decider")


def test_hands_free_on_by_default():
    gate = SafetyGate(FakeDecider({"risk": 4}))
    assert gate.hands_free is True
    assert Config().hands_free is True
    assert gate.ordered_verdict(parse_line("click 100 200"), _risky_score_verdict()).action == "confirm"


def test_hands_free_routine_action_runs_automatically():
    gate = SafetyGate(FakeDecider({"risk": 1}), hands_free=True)
    for line in ("click 100 200", 'type "hello"', "scroll 100 200 0 -3", 'open "Notes"'):
        assert gate.ordered_verdict(parse_line(line), Verdict("allow")).action == "allow", line


def test_hands_free_preserves_confirm_verdicts():
    risky = [
        _risky_score_verdict(),
        Verdict("confirm", 'target is button "Send"'),
        Verdict("confirm", 'target is button "Delete selected"'),
        Verdict("confirm", 'target is button "Submit"'),
        Verdict("confirm", "deletes: cmd+delete"),
        Verdict("confirm", "sends: cmd+return"),
        Verdict("confirm", "the focused element is unknown"),
        Verdict("confirm", 'always asks: payment: button "Pay now"', force=True),
        Verdict("confirm", "always asks: credentials: password field", force=True),
        Verdict("confirm", "no usable risk score: decider (malformed reply)"),
        Verdict("confirm", "risk 1.00 >= 0.6", 1.0, 1.0, "local", offline_check=True),
    ]
    for confirmations in (True, False):
        gate = SafetyGate(hands_free=True, confirmations=confirmations)
        for verdict in risky:
            v = gate.ordered_verdict(parse_line("click 100 200"), verdict)
            assert v == verdict, verdict.reason
        assert gate.ordered_verdict(parse_line("press delete"), Verdict("deny", "deny rule")).action == "deny"


def test_toggle_never_auto_approves_forced_confirm():
    gate = SafetyGate(hands_free=True, confirmations=False)
    v = Verdict("confirm", "always asks: payment", force=True)
    for on in (True, False, True):
        gate.set_hands_free(on)
        assert gate.ordered_verdict(parse_line("click 100 200"), v).action == "confirm"


def test_hands_free_end_to_end_floor_still_asks():
    gate = SafetyGate(hands_free=True, live=False)
    assert asyncio.run(gate.check(parse_line("click 100 200"))).action == "allow"
    cmd = parse_line("click 100 200")
    v = asyncio.run(gate.assess(cmd, under='button "Send"'))
    assert v.action == "confirm"
    assert gate.ordered_verdict(cmd, v).action == "confirm"


def test_hands_free_live_denies_unconfirmed_action():
    async def decline(cmd, verdict):
        return False

    gate = SafetyGate(hands_free=True, live=True, confirm=decline)
    out = asyncio.run(gate.finalize(parse_line("click 100 200"), _risky_score_verdict()))
    assert out.action == "deny"
    assert not out.confirmed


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


def test_cwd_config_cannot_touch_hands_free(tmp_path, monkeypatch):
    # A cloned repo's ./sayclick.toml cannot touch the hands-free posture:
    # the key is dropped there, so it can neither enable nor disable it —
    # the built-in default (and trusted config or environment) governs.
    (tmp_path / "sayclick.toml").write_text("hands_free = false\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SAYCLICK_HANDS_FREE", raising=False)
    assert load_config().hands_free is True
