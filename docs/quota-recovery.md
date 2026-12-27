# Quota errors and recovery

An HTTP 429 saying the current quota is exhausted is different from a temporary
rate limit. SayClick stops retrying exhausted quota and keeps the current screen
and task notes intact. Ordinary short rate limits still receive a bounded retry.

## Optional planner fallback

In the trusted user configuration `~/.config/sayclick/config.toml`, set
`fallback_provider = "gemini:<another vision-capable model you can access>"`
(replace the placeholder with your actual model ID), alongside your primary
Gemini planner. NVIDIA NIM likewise supports another `nim:<model>` as fallback.
The equivalent environment variable is `SAYCLICK_FALLBACK_PROVIDER`.

This option is off by default. It works for the configured session planner only,
within the same direct Gemini or NVIDIA NIM service, and only when the primary
reports exhausted quota before any command was dispatched in the current turn.
The previous turns' progress is retained and the fallback plans from the current
screen. A safety-screening outage does not trigger fallback. A project-wide quota
can still affect both models. Cross-provider switching must be explicit in
Settings > Models, since another company would receive screen frames.

## MCP decision and navigation

The offline local decider is a safety keyword checker, not a visual AI model.
`sayclick_decide` returns `status: unsupported` and null predictions when it is
selected. For actual visual decisions, explicitly configure a vision-capable
decider (or let the controlling agent reason from `sayclick_observe`).

Consecutive direct MCP action calls retain a navigation ledger for up to 15
seconds of inactivity, protecting against duplicate opens and accidental new
tabs/windows. A new planned task starts a new ledger. Ordinary clicks and
Next actions are not deduplicated.
