# Verify after act

Sayclick's rule: an action is not "ok" until something observed it land.
Upstream Freefall issue #214 (background `type` reporting ok while nothing
was typed) is the failure class this closes.

## Brain side (implemented)
`sayclick.server.dispatch.verification_error` inspects the client's ack
`observed` object (schema in `protocol/sayclick-protocol.v1.json`).
`verified: false`, a `typed_chars` count short of the `type`/`el_type`
text, `clicked: false`, `opened: false`, `scrolled: false` or
`landed: false` turns an `ok: true` ack into an `unverified_action`
error, so the planner replans instead of believing a blind success.
Malformed observations (wrong types, negative counts) fail closed the
same way. Existing brain checks already refuse "done" when the last
action changed nothing on screen.

## Client side (next)
The macOS Swift client should populate `observed` (Sayclick is Mac-only):
- after typing: re-read the focused element's value/selection and report
  `typed_chars` actually present (never the text itself);
- after clicking: report `clicked` from the accessibility/UIA/AT-SPI
  action result, or `verified: false` when it cannot tell;
- background mode especially: confirm the target app/element still had
  focus at post time, else report `verified: false`.

Until a client reports observations, the brain keeps the old behaviour for
that client — no false errors, but also no blind trust once reporting lands.
