"""Select a visual verifier without changing the safety checker."""

from ..config import split_spec
from ..decide import get_decider


def can_see(decider):
    if decider is None or getattr(decider, "offline", False) is True or getattr(decider, "text_only", False) is True:
        return False
    return getattr(getattr(decider, "provider", None), "supports_images", True) is not False


def choose_verifier(decider, cfg, live_spec, grounder):
    if can_see(decider):
        return decider
    if grounder is None or not cfg.grounder:
        return None
    vendor, model = split_spec(cfg.grounder)
    live_vendor, _ = split_spec(live_spec)
    gemini = vendor in ("gemini", "google", "gemini-computer-use")
    same_live_recipient = gemini and live_vendor in ("gemini", "gemini-live", "gemini-duplex")
    # Only use a model whose screen recipient is already selected. The
    # Gemini computer-use adapter emits commands, so use the ordinary
    # Gemini adapter with the exact same model and configured endpoint.
    if not model or not (same_live_recipient or cfg.grounder == cfg.provider):
        return None
    if gemini and cfg.api_key("gemini"):
        spec = f"structured:gemini:{model}"
    elif vendor in ("nim", "nvidia") and cfg.api_key("nim"):
        spec = f"structured:{cfg.grounder}"
    else:
        return None
    try:
        verifier = get_decider(spec, cfg)
    except Exception:
        # Do not prevent Live speech or AX navigation on an adapter error.
        return None
    return verifier if can_see(verifier) else None
