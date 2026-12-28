"""Request-scoped browser navigation deduplication.

No URL text is retained. A new user request starts a new ledger. Repeated
Next clicks and ordinary form actions are deliberately not deduplicated.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit, urlunsplit

from .instant import is_browser


def url_key(text: str) -> bytes | None:
    try:
        u = urlsplit(text.strip())
        if u.scheme.lower() not in {"http", "https"} or not u.netloc:
            return None
        # Host case and an empty root path are not new destinations; preserve
        # case-sensitive paths, query, fragment and scheme.
        value = urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path or "/", u.query, u.fragment))
        return hashlib.sha256(value.encode()).digest()
    except (ValueError, UnicodeError):
        return None


def multiple_tabs_requested(text: str) -> bool:
    return bool(
        re.search(
            r"\b(?:multiple|separate|two|three|four|different|new) tabs\b|\b(?:another|second|third) tab\b", text, re.I
        )
    )


def browser_tab_command(cmd, app: str | None) -> bool:
    return (
        is_browser(app)
        and cmd.verb == "press"
        and set(cmd.args.get("keys", ())) in ({"cmd", "t"}, {"control", "t"}, {"cmd", "n"}, {"control", "n"})
    )


class NavigationLedger:
    def __init__(self):
        self.urls: set[bytes] = set()
        self.blank_app: str | None = None
        self.typed_url: bytes | None = None
        self.address_app: str | None = None
        self.did_navigate = False
        self.allow_multiple_tabs = False

    def refusal(self, cmd, app: str | None) -> str | None:
        key = url_key(cmd.args.get("text", "")) if cmd.verb == "open" else None
        if key is not None:
            if key in self.urls:
                return "That website was already opened in this request. Inspect the existing tab; don't open another."
            if self.blank_app is not None and (app is None or self.blank_app == app):
                return "You already opened a blank browser tab. Use that tab's address bar rather than opening a second tab."
        if browser_tab_command(cmd, app):
            if self.blank_app == app:
                return "A new tab was already opened. Inspect and use it; do not create a second blank tab."
            if self.urls and not self.allow_multiple_tabs:
                return "A website was already opened in this request. Use the existing tab, or open a distinct requested URL directly."
        return None

    def record(self, cmd, app: str | None):
        """Record an acknowledged action (or a potentially executed open)."""
        if self.blank_app is not None and app is not None and app != self.blank_app:
            self.blank_app = None
            self.typed_url = None
        if self.address_app is not None and app is not None and app != self.address_app:
            self.address_app = None
            self.typed_url = None
        if cmd.verb == "open":
            self.address_app = None
            key = url_key(cmd.args.get("text", ""))
            if key is not None:
                self.urls.add(key)
                self.did_navigate = True
            self.blank_app = None
            self.typed_url = None
        elif browser_tab_command(cmd, app):
            self.blank_app = app
            self.typed_url = None
            self.did_navigate = True
        elif (
            cmd.verb == "press"
            and is_browser(app)
            and set(cmd.args.get("keys", ()))
            in (
                {"cmd", "l"},
                {"control", "l"},
            )
        ):
            self.address_app = app
            self.typed_url = None
        elif cmd.verb in {"type", "el_type"} and app is not None and app in (self.blank_app, self.address_app):
            self.typed_url = url_key(cmd.args.get("text", ""))
        elif (
            cmd.verb == "press"
            and app is not None
            and app in (self.blank_app, self.address_app)
            and self.typed_url is not None
        ):
            if set(cmd.args.get("keys", ())) & {"return", "enter"}:
                self.urls.add(self.typed_url)
                self.did_navigate = True
                self.address_app = None
                self.blank_app = None
                self.typed_url = None
