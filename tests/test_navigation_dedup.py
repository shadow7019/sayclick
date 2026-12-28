"""Focused tests for navigation idempotency without running a real browser."""

from types import SimpleNamespace

from sayclick.navigation import NavigationLedger, multiple_tabs_requested, url_key
from sayclick.live.recovery import ActionRecovery


def cmd(verb, **args):
    return SimpleNamespace(verb=verb, args=args)


def test_url_canonicalization_and_single_open_per_request():
    ledger = NavigationLedger()
    opened = cmd("open", text="https://EXAMPLE.org")
    repeated = cmd("open", text="https://example.org/")
    assert ledger.refusal(opened, "Safari") is None
    ledger.record(opened, "Safari")
    assert ledger.refusal(repeated, "Safari")
    assert not ledger.refusal(cmd("open", text="https://example.org/News"), "Safari")
    assert url_key("https://example.org/News") != url_key("https://example.org/news")
    assert NavigationLedger().refusal(repeated, "Safari") is None


def test_blank_tab_is_reused_and_not_opened_twice():
    ledger = NavigationLedger()
    tab = cmd("press", keys=["cmd", "t"])
    website = cmd("open", text="https://example.org")
    ledger.record(tab, "Safari")
    assert ledger.refusal(tab, "Safari")
    assert ledger.refusal(website, "Safari")
    ledger.record(cmd("press", keys=["cmd", "l"]), "Safari")
    ledger.record(cmd("type", text="https://example.org"), "Safari")
    ledger.record(cmd("press", keys=["return"]), "Safari")
    assert ledger.refusal(website, "Safari")
    assert ledger.refusal(tab, "Safari")
    ledger.allow_multiple_tabs = multiple_tabs_requested("Open two tabs")
    assert ledger.refusal(tab, "Safari") is None


def test_browser_only_and_normal_next_controls_unrestricted():
    ledger = NavigationLedger()
    tab = cmd("press", keys=["cmd", "t"])
    ledger.record(tab, "TextEdit")
    assert ledger.refusal(tab, "TextEdit") is None
    assert not ledger.did_navigate
    next_button = cmd("click", x=100, y=100)
    for _ in range(4):
        assert ledger.refusal(next_button, "Safari") is None


def test_recovery_contains_separate_request_ledger():
    first, second = ActionRecovery(), ActionRecovery()
    website = cmd("open", text="https://example.org")
    first.navigation.record(website, "Safari")
    assert first.navigation.refusal(website, "Safari")
    assert second.navigation.refusal(website, "Safari") is None
