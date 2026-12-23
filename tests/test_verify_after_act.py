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
