"""Focused quota and direct navigation recovery tests (no hosted API calls)."""

from types import SimpleNamespace

from sayclick.navigation import NavigationLedger
from sayclick.providers.base import ProviderError, blip_delay, next_step, quota_exhausted


def cmd(verb, **args):
    return SimpleNamespace(verb=verb, args=args)


def test_hard_quota_does_not_retry():
    error = ProviderError("HTTP 429 from generativelanguage.googleapis.com: You exceeded your current quota.")
    assert quota_exhausted(error)
    assert blip_delay(error) is None
    assert "quota exhausted" in next_step(error).lower()


def test_transient_rate_limit_still_retries():
    error = ProviderError("Too many requests", status=429, retry_after=2)
    assert not quota_exhausted(error)
    assert blip_delay(error) == 2


def test_safety_screening_outage_is_not_quota():
    error = ProviderError("content safety screening is temporarily unavailable", status=503)
    assert not quota_exhausted(error)


def test_blank_window_and_missing_focus_never_open_second_tab():
    ledger = NavigationLedger()
    ledger.record(cmd("press", keys=["cmd", "n"]), "Safari")
    assert ledger.refusal(cmd("press", keys=["cmd", "t"]), "Safari")
    assert ledger.refusal(cmd("open", text="https://example.org"), None)


def test_address_bar_navigation_is_deduplicated():
    ledger = NavigationLedger()
    ledger.record(cmd("press", keys=["cmd", "l"]), "Safari")
    ledger.record(cmd("type", text="https://example.org"), "Safari")
    ledger.record(cmd("press", keys=["return"]), "Safari")
    assert ledger.refusal(cmd("open", text="https://example.org/"), "Safari")
    assert ledger.refusal(cmd("press", keys=["cmd", "t"]), "Safari")
    assert not ledger.refusal(cmd("click", x=12, y=14), "Safari")


def test_different_app_and_new_scope_do_not_block_navigation():
    ledger = NavigationLedger()
    ledger.record(cmd("press", keys=["cmd", "n"]), "Safari")
    site = cmd("open", text="https://example.org")
    assert not ledger.refusal(site, "Chrome")
    assert not NavigationLedger().refusal(site, "Safari")
