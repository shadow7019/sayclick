"""Pointer lanes: a fast model that does the mouse work for one instruction.

The planner (any provider) writes `point "Click the Search button"`. The brain
hands the instruction to the configured pointer, which watches the target
app's frames and returns ordinary command lines (move, click, double, drag,
scroll). Each line goes through the safety gate and the client like any other.

    pointer = ""                          off (default)
    pointer = "dexter"                    dexter-server on this Mac
                                          (ws://127.0.0.1:8770/ws, or
                                          SAYCLICK_DEXTER_URL when set)
    pointer = "dexter:ws://host:8765/ws"  dexter-server at that URL

When Dexter cannot be reached and has not acted yet, a simple click
instruction falls back to the general VLM grounder (`grounder` config) --
but only when that grounder is one the user chose (named in config/env) or
runs on this computer, so frames never gain a new cloud recipient just
because the local server is down. See grounder_fallback_spec().
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from ..config import Config, split_spec
from .dexter import DEFAULT_DEXTER_URL, DexterPointer, PointerError, PointResult, check_url, cleartext_remote

__all__ = [
    "Pointer",
    "PointResult",
    "PointerError",
    "get_pointer",
    "pointer_url",
    "guard_for",
    "grounder_fallback_spec",
    "FallbackPointer",
    "GrounderPointer",
    "DEFAULT_DEXTER_URL",
]


class Pointer(Protocol):
    name: str

    async def point(
        self,
        instruction: str,
        *,
        frames,
        dispatch: Callable[[str], Awaitable[bool]],
        should_stop: Callable[[], bool] = ...,
    ) -> PointResult: ...


def pointer_url(spec: str, cfg: Config) -> str:
    vendor, rest = split_spec(spec)
    if vendor != "dexter":
        raise PointerError(f"unknown pointer {spec!r} (use dexter or dexter:ws://host:port/ws)")
    url = rest or cfg.dexter_url or DEFAULT_DEXTER_URL
    check_url(url)
    if cleartext_remote(url) and not cfg.dexter_allow_cleartext:
        raise PointerError(
            f"{url} would send app frames to another host unencrypted. Use wss:// or an SSH tunnel to a "
            "127.0.0.1 port, or set SAYCLICK_DEXTER_ALLOW_CLEARTEXT=1 on a network you trust"
        )
    return url


def guard_for(cfg: Config) -> Callable[[bytes], None] | None:
    """privacy.check against cfg.pointer_guard_box, or None when unset."""
    if not cfg.pointer_guard_box:
        return None
    try:
        x0, y0, x1, y1 = (int(v) for v in cfg.pointer_guard_box.split(","))
    except ValueError as exc:
        raise PointerError("pointer_guard_box must be x0,y0,x1,y1") from exc
    from ..privacy import check

    return lambda jpeg: check(jpeg, (x0, y0, x1, y1))


def grounder_fallback_spec(cfg: Config) -> str | None:
    """The VLM grounder spec a down Dexter may fall back to, or None.

    Only a grounder the user named (config file, environment or flag:
    cfg.named) or one that runs on this computer (safety.egress.is_local).
    The built-in default grounder is a hosted model the user may never have
    chosen; sending it target-app frames because a local server is down
    would add a recipient behind their back.
    """
    spec = (cfg.grounder or "").strip()
    if not spec:
        return None
    if "grounder" in getattr(cfg, "named", frozenset()):
        return spec
    from ..safety.egress import is_local

    return spec if is_local("provider", spec, cfg) else None


# Only a plain click can be re-expressed as one grounder locate + click.
# Double/right clicks, drags, scrolls and typing keep Dexter's error, as
# does a keyboard press ("press return" is not a target to click).
_CLICK = re.compile(r"^(?:click|press|tap)\s+(?:on\s+)?(.+?)\.?$", re.I | re.S)
_KEYS = frozenset(
    {"return", "enter", "escape", "esc", "tab", "space", "delete", "backspace", "up", "down", "left", "right"}
)


def _click_target(instruction: str) -> str | None:
    match = _CLICK.match(instruction.strip())
    if not match:
        return None
    target = match.group(1).strip()
    if target.strip("\"'").lower() in _KEYS or re.match(r"(?:and\s+)?(?:drag|hold)\b", target, re.I):
        return None
    return target


class GrounderPointer:
    """Pointer lane of last resort: locate with the VLM grounder, click there.

    The click line goes through the caller's dispatch, so the safety gate,
    mode and confirmations apply exactly as for a Dexter line. The frame
    guard (pointer_guard_box) runs before the frame reaches the grounder.
    """

    name = "grounder"

    def __init__(self, make_grounder: Callable, *, guard: Callable[[bytes], None] | None = None):
        self._make_grounder = make_grounder
        self._grounder = None
        self.guard = guard

    async def point(
        self,
        instruction: str,
        *,
        frames,
        dispatch: Callable[[str], Awaitable[bool]],
        should_stop: Callable[[], bool] = lambda: False,
        stop_after_press: bool = False,
    ) -> PointResult:
        target = _click_target(instruction)
        if target is None:
            return PointResult("error", "grounder fallback only handles a simple click instruction")
        frame = frames.newest()
        if frame is None:
            return PointResult("error", "no frame")
        if should_stop():
            return PointResult("stopped", "interrupted")
        if self.guard is not None:
            try:
                self.guard(frame.jpeg)
            except Exception as exc:
                return PointResult("error", f"frame guard: {exc}")
        t0 = time.perf_counter()
        try:
            if self._grounder is None:
                self._grounder = self._make_grounder()
            point = await self._grounder.locate(target, frame)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return PointResult("error", f"grounder fallback failed: {type(exc).__name__}")
        if point is None:
            return PointResult("impossible", "grounder fallback did not find the target")
        if should_stop():
            return PointResult("stopped", "interrupted")
        line = f"click {point[0]} {point[1]}"
        try:
            ok = await dispatch(line)
        except asyncio.CancelledError:
            raise
        except Exception:
            ok = False  # the dispatching caller already recorded the failure
        result = PointResult(
            "pressed" if stop_after_press else "done",
            f"grounder fallback ({getattr(self._grounder, 'name', 'grounder')})",
            steps=1,
            lines=[line],
        )
        result.setup_ms = (time.perf_counter() - t0) * 1000
        result.first_press_ms = result.setup_ms
        if not ok:
            result.status, result.detail = "stopped", f"command not run: {line}"
        return result


class FallbackPointer:
    """Dexter first; the grounder only when Dexter errored before acting.

    Never after Dexter dispatched a line (a fallback click could repeat an
    action that already ran), and never past a frame-guard refusal (the
    guard exists to keep that frame from leaving the brain).
    """

    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name

    async def point(self, instruction: str, **kwargs) -> PointResult:
        result = await self.primary.point(instruction, **kwargs)
        if (
            result.status != "error"
            or result.lines
            or result.detail.startswith("frame guard")
            or result.detail in ("empty instruction", "no frame")
            or _click_target(instruction) is None
        ):
            return result
        fallback = await self.fallback.point(instruction, **kwargs)
        # "stopped" too: the gate refusing the fallback click must surface,
        # not be masked by Dexter's connection error.
        if fallback.status in ("done", "pressed", "stopped"):
            fallback.detail = f"dexter unavailable ({result.detail}); {fallback.detail}"
            return fallback
        result.detail = f"{result.detail}; {fallback.detail}" if fallback.detail else result.detail
        return result


def get_pointer(spec: str, cfg: Config) -> Pointer | None:
    if not spec or spec.strip().lower() in ("off", "none"):
        return None
    from .. import __version__

    guard = guard_for(cfg)
    dexter = DexterPointer(
        pointer_url(spec, cfg),
        key=cfg.api_key("dexter"),
        max_seconds=cfg.pointer_max_seconds,
        max_presses=cfg.pointer_max_presses,
        guard=guard,
        package_version=f"sayclick-{__version__}",
    )
    fallback_spec = grounder_fallback_spec(cfg)
    if fallback_spec is None:
        return dexter

    def make_grounder():
        # Built lazily, on the first fallback: a grounder that cannot be
        # constructed must not break a working Dexter lane.
        from ..live.resolve import ProviderGrounder

        return ProviderGrounder(fallback_spec, cfg)

    return FallbackPointer(dexter, GrounderPointer(make_grounder, guard=guard))
