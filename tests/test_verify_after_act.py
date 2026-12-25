"""Verify-after-act: an ok ack with a failed/short observation is an error."""

from sayclick.commands import parse_line
from sayclick.server.dispatch import verification_error


def test_no_observation_keeps_old_behaviour():
    assert verification_error(parse_line('type "hello"'), None) is None
    assert verification_error(parse_line('type "hello"'), {"via": "ax"}) is None


def test_verified_false_is_an_error():
    err = verification_error(parse_line("click 10 20"), {"verified": False})
    assert err and err.startswith("unverified_action")


def test_short_typing_is_an_error():
    err = verification_error(parse_line('type "hello"'), {"typed_chars": 0})
    assert err and "0 of 5" in err
    assert verification_error(parse_line('type "hello"'), {"typed_chars": 5}) is None


def test_click_not_landed_is_an_error():
    err = verification_error(parse_line("click 10 20"), {"clicked": False})
    assert err and "did not land" in err
    assert verification_error(parse_line("click 10 20"), {"clicked": True}) is None


def test_stringified_observations_are_coerced():
    """Clients have sent the schema's booleans and typed_chars as strings;
    the exact encodings are unambiguous, so they verify like the native types
    (the Mac app coerces on its side too, docs/VERIFY-AFTER-ACT.md)."""
    assert verification_error(parse_line("click 10 20"), {"clicked": "false"}) is not None
    assert verification_error(parse_line("click 10 20"), {"clicked": "true"}) is None
    assert verification_error(parse_line('type "hi"'), {"typed_chars": "2"}) is None
    assert verification_error(parse_line('type "hi"'), {"typed_chars": "1"}) is not None
    # `focused` is type-checked, not acted on: coerced strings read like bools.
    assert verification_error(parse_line("click 10 20"), {"focused": "true"}) is None
    assert verification_error(parse_line("click 10 20"), {"focused": "yes"}) is not None


def test_string_lookalikes_still_fail_closed():
    """Anything but the exact encodings is not proof."""
    assert verification_error(parse_line("click 10 20"), {"clicked": "1"}) is not None
    assert verification_error(parse_line("click 10 20"), {"clicked": "TRUE"}) is not None
    assert verification_error(parse_line("click 10 20"), {"clicked": "yes"}) is not None
    assert verification_error(parse_line('type "hi"'), {"typed_chars": "-1"}) is not None
    assert verification_error(parse_line('type "hi"'), {"typed_chars": "1.0"}) is not None
