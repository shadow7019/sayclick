"""Hardening edge cases: malformed observations, unlimited budgets, caps."""

from sayclick.commands import MAX_TYPE_CHARS, MAX_WAIT_MS, parse_line
from sayclick.config import Config, load_config
from sayclick.server.dispatch import verification_error


def test_malformed_observation_fails_closed():
    cmd = parse_line("click 10 20")
    for observed in ({"verified": "yes"}, {"clicked": 1}, {"verified": None}):
        err = verification_error(cmd, observed)
        assert err and err.startswith("unverified_action"), observed


def test_malformed_typed_chars_fails_closed():
    """Exact digit strings coerce (clients have stringified the integer);
    anything else — signs, decimals, bools — is not a count and fails closed."""
    cmd = parse_line('type "hello"')
    for observed in ({"typed_chars": "-1"}, {"typed_chars": "5.0"}, {"typed_chars": -1}, {"typed_chars": True}):
        err = verification_error(cmd, observed)
        assert err and "malformed" in err, observed
    assert verification_error(cmd, {"typed_chars": "5"}) is None
    assert verification_error(cmd, {"typed_chars": 5}) is None
    assert verification_error(cmd, {"typed_chars": 99}) is None


def test_open_scroll_drag_observations():
    assert verification_error(parse_line('open "Notes"'), {"opened": False})
    assert verification_error(parse_line('open "Notes"'), {"opened": True}) is None
    assert verification_error(parse_line("scroll 100 200 0 -3"), {"scrolled": False})
    assert verification_error(parse_line("drag 1 2 3 4"), {"landed": False})


def test_unlimited_turns_and_seconds_config(tmp_path, monkeypatch):
    monkeypatch.delenv("SAYCLICK_MAX_TURNS", raising=False)
    monkeypatch.delenv("SAYCLICK_MAX_SECONDS", raising=False)
    f = tmp_path / "config.toml"
    f.write_text("max_turns = -1\nmax_seconds = -1\n")
    cfg = load_config(str(f))
    assert cfg.turns_for("drive") == -1
    assert cfg.turns_for("dry-run") == -1
    assert cfg.max_seconds == -1


def test_raised_caps():
    assert MAX_TYPE_CHARS == 2000  # kept: safety-gate scan perf
    assert MAX_WAIT_MS >= 120_000
    assert Config().max_seconds >= 600
