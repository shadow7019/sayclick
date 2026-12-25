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
same way — with one tolerance: clients have sent the schema's booleans
and integer as their exact string encodings ("true"/"false", digit
strings), so `native_observed` coerces those and nothing else; any
other type still fails closed (`tests/test_verify_after_act.py`,
`tests/test_hardening_edges.py`). Existing brain checks already refuse
"done" when the last action changed nothing on screen.

## Client side (macOS, implemented)
The Swift client reports observations on every ack:
- after typing (`ax-insert`, `ax-value`, element `replaceSelection`): the
  insert is verified by an accessibility read-back (`waitForAXInsert`), and
  the ack reports `typed_chars` — how many characters the field now holds,
  never the text itself (`Executor.typeObserved`; the protocol forbids typed
  text in `observed`, so the field's `value` is dropped from the summary);
- after focusing: `focused`, whether the AX focused element is the target
  (a native boolean on the wire since `observedJSON` coerces the schema's
  fields out of their string forms);
- password (secure) fields: the value is never read back, so no
  `typed_chars` is claimed for them;
- background mode: keys go to a process the client named, and the ack
  carries the pid and the focused element's facts (minus its text).

## Rust clients (Windows/Linux)
`clients/core` returns `observed` as free-form JSON, so it can send native
types directly; backends currently report `via` only. Populate `clicked` /
`typed_chars` there the same way when those backends gain AX/UIA/AT-SPI
read-backs; until then the brain keeps the old behaviour for them — no
false errors, but also no blind trust once reporting lands.
