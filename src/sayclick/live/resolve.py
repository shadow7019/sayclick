"""Resolve a spoken target ("the search field", "the second result") to a point.

Order, cheapest first:
1. the accessibility tree from the client (zero model cost, a few ms);
2. a grounding model on the newest frame (configurable: Gemini computer use,
   any vision model through a provider spec, or a local MLX/LM Studio server
   through `openai-compatible:` / `lmstudio:`).

The live model never sends raw coordinates it is unsure of: it names the
target and this module finds it.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from ..capture.ring import FrameRing
from ..commands import Command, parse_line
from ..elements import ElementStore, ElementTable
from ..providers.base import Message
from ..types import Frame

TEXT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "AXSecureTextField"}
BUTTON_ROLES = {
    "AXButton",
    "AXMenuButton",
    "AXPopUpButton",
    "AXLink",
    "AXCheckBox",
    "AXRadioButton",
    "AXTab",
    "AXTabButton",
    "AXMenuItem",
}
ROLE_WORDS: dict[str, set[str]] = {
    "field": TEXT_ROLES,
    "box": TEXT_ROLES,
    "input": TEXT_ROLES,
    "textbox": TEXT_ROLES,
    "searchbox": TEXT_ROLES,
    "bar": TEXT_ROLES,
    "button": {"AXButton", "AXMenuButton", "AXPopUpButton", "AXTabButton"},
    "password": {"AXSecureTextField"},
    "link": {"AXLink"},
    "checkbox": {"AXCheckBox"},
    "tab": {"AXTab", "AXTabButton"},
    "radio": {"AXRadioButton"},
    "switch": {"AXSwitch", "AXCheckBox"},
    "slider": {"AXSlider"},
    "dropdown": {"AXPopUpButton", "AXComboBox", "AXMenuButton"},
    "row": {"AXRow"},
    "cell": {"AXCell"},
    "menu": {"AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXMenuBarItem"},
}
ORDINALS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "last": -1,
}
STOP = {
    "the",
    "a",
    "an",
    "on",
    "in",
    "of",
    "to",
    "at",
    "for",
    "please",
    "that",
    "this",
    "it",
    "one",
    "item",
    "element",
    "named",
    "called",
    "labeled",
    "with",
    "list",
    "page",
    "screen",
    "window",
    "click",
    "open",
    "press",
    "tap",
}
INTERACTIVE = (
    TEXT_ROLES
    | BUTTON_ROLES
    | {"AXCell", "AXRow", "AXMenuBarItem", "AXDisclosureTriangle", "AXImage", "AXStaticText", "AXSlider", "AXSwitch"}
)


def words(text: str) -> list[str]:
    out = []
    # Keep combining marks in scripts such as Hindi as part of the word.
    normalized = unicodedata.normalize("NFKC", text).casefold()
    tokens = "".join(
        ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in normalized
    ).split()
    for w in tokens:
        out.append(w[:-1] if w.isascii() and len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


@dataclass
class Found:
    x: int
    y: int
    label: str
    via: str  # "ax" | "grounder:<name>"
    ms: float
    score: float = 1.0
    role: str = ""
    frame: Frame | None = None  # image present when AX/visual grounding started, not serialized
    context: tuple | None = None  # immutable app/display snapshot taken before lookup

    def as_dict(self) -> dict[str, Any]:
        return {"x": self.x, "y": self.y, "label": self.label, "via": self.via, "ms": round(self.ms, 1)}


def live_frame_context(session, frame: Frame) -> tuple:
    """Snapshot the app and coordinate space before an asynchronous lookup.
    Frame metadata can be populated after the JPEG arrives, so copy values
    rather than keeping a mutable metadata reference."""
    state = getattr(session, "state", {})
    from ..capture.evidence import geometry

    return (
        *geometry(frame),
        getattr(session, "target_app", None),
        state.get("frontmost_app"),
        state.get("frontmost_bundle"),
    )


def candidate_text(c: dict) -> str:
    # Editable content is not the control name.
    keys = ("title", "label", "placeholder", "id", "help", "ancestor")
    if c.get("role") not in TEXT_ROLES:
        keys += ("value",)
    return " ".join(str(c.get(k) or "") for k in keys)


def describe(c: dict) -> str:
    name = next((c[k] for k in ("title", "label", "placeholder", "help", "ancestor", "id") if c.get(k)), "")
    return f"{c.get('role', '')} '{name}'".strip()


def score_candidate(target_words: list[str], roles: set[str] | None, c: dict) -> float:
    if c.get("enabled") is False:
        return 0.0
    cw = set(words(candidate_text(c)))
    if not target_words:
        s = 0.6 if roles else 0.0
    else:
        hit = sum(1 for w in target_words if w in cw)
        # Partial names cannot justify a deterministic coordinate click.
        if hit != len(target_words):
            return 0.0
        names = [set(words(str(c.get(k) or ""))) for k in ("title", "label", "placeholder")]
        wanted = set(target_words)
        if any(wanted == name for name in names):
            s = 1.0
        elif any(wanted <= name for name in names):
            s = 0.90
        elif wanted <= cw:
            s = 0.80
        else:
            s = 0.70
    role = c.get("role", "")
    if roles and role not in roles:
        return 0.0
    if role == "AXStaticText":
        s *= 0.8
    elif role not in INTERACTIVE:
        s *= 0.6
    if c.get("w", 1) <= 0 or c.get("h", 1) <= 0:
        s = 0.0
    return min(s, 1.0)


def match_ax(target: str, candidates: list[dict], threshold: float = 0.5) -> tuple[dict, float] | None:
    """Best AX candidate for a description, with ordinals ("second result")."""
    toks = words(target)
    ordinal = next((ORDINALS[t] for t in toks if t in ORDINALS), None)
    roles: set[str] | None = None
    for t in toks:
        if t in ROLE_WORDS:
            roles = (roles or set()) | ROLE_WORDS[t]
    content = [t for t in toks if t not in STOP and t not in ORDINALS and t not in ROLE_WORDS]
    # Compound roles are constraints, not a union of unrelated UI types.
    pairs = set(zip(toks, toks[1:]))
    if ("menu", "item") in pairs:
        roles = {"AXMenuItem"}
    elif ("menu", "button") in pairs:
        roles = {"AXMenuButton", "AXPopUpButton"}
    elif ("radio", "button") in pairs:
        roles = {"AXRadioButton"}
    elif ("menu", "bar") in pairs:
        roles = {"AXMenuBarItem"}
    if "tab" in toks:
        # Require the name of the tab, not an unrelated page link or text field.
        # Ambiguous named tabs go to visual grounding instead of guessing.
        content = [w for w in content if w != "browser"]
        tabs = []
        for c in candidates:
            if (
                c.get("role") not in ROLE_WORDS["tab"]
                or c.get("enabled") is False
                or c.get("w", 0) <= 0
                or c.get("h", 0) <= 0
            ):
                continue
            names = [set(words(str(c.get(k) or ""))) for k in ("title", "label", "placeholder")]
            if not content or any(set(content) <= name for name in names):
                tabs.append(c)
        if ordinal is None:
            if len(tabs) != 1:
                return None
            return tabs[0], 1.0
        tabs.sort(key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0)))
        i = len(tabs) - 1 if ordinal == -1 else ordinal - 1
        return (tabs[i], 1.0) if 0 <= i < len(tabs) else None
    scored = [(score_candidate(content, roles, c), c) for c in candidates]
    scored = [(s, c) for s, c in scored if s > 0]
    if not scored:
        return None
    best = max(s for s, _ in scored)
    if best < threshold:
        return None
    if ordinal is None:
        # Equal matches: what sits in an open menu, popover, sheet or dialog
        # wins. Without a unique winner, leave resolution to other evidence.
        tied = [(s, c) for s, c in scored if s >= best - 0.05]
        layered = [(s, c) for s, c in tied if c.get("layer")]
        if layered:
            tied = layered
        if len(tied) != 1:
            return None  # require more evidence rather than the first matching coordinate
        s, c = tied[0]
        return c, s
    # Ordinals: among good matches, keep the most common role (rows of
    # results rather than the heading that also says "results"), then count
    # in reading order.
    group = [(s, c) for s, c in scored if s >= best - 0.15]
    counts: dict[str, int] = {}
    for _, c in group:
        counts[c.get("role", "")] = counts.get(c.get("role", ""), 0) + 1
    role = max(counts, key=lambda r: (counts[r], r in INTERACTIVE and r != "AXStaticText"))
    group = sorted(
        (c for _, c in group if c.get("role", "") == role), key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0))
    )
    if not group:
        return None
    i = len(group) - 1 if ordinal == -1 else ordinal - 1
    if i >= len(group):
        return None
    return group[i], best


def navigation_controls(candidates, width: int, height: int, limit: int = 40) -> list[dict]:
    """A bounded, value-free inventory of current AX controls.
    Evidence only, not a click target or proof of visual visibility.
    """
    items = []
    for c in candidates:
        if not isinstance(c, dict) or c.get("enabled") is False:
            continue
        role = c.get("role")
        if not isinstance(role, str) or role not in INTERACTIVE or role == "AXStaticText":
            continue
        coords = [c.get(k) for k in ("x", "y", "w", "h")]
        if any(type(n) not in (int, float) or not math.isfinite(n) for n in coords):
            continue
        x, y, w, h = coords
        if not (0 <= x < width and 0 <= y < height and w > 0 and h > 0 and x + w / 2 < width and y + h / 2 < height):
            continue
        name = (
            ""
            if role == "AXSecureTextField"
            else next((str(c[k]) for k in ("title", "label", "placeholder", "help", "ancestor") if c.get(k)), "")
        )
        name = " ".join("".join(ch for ch in name if ch.isprintable()).split())[:120]
        if not name and role not in TEXT_ROLES:
            continue
        horizontal = ("left", "center", "right")[min(2, int(3 * (x + w / 2) / width))]
        vertical = ("top", "middle", "bottom")[min(2, int(3 * (y + h / 2) / height))]
        item = {"role": role, "name": name, "region": f"{vertical} {horizontal}"}
        if c.get("layer"):
            item["in_open_layer"] = True
        items.append((not bool(c.get("layer")), y, x, item))
    items.sort(key=lambda row: row[:3])
    return [row[3] for row in items[:limit]]


class GroundingUnavailable(RuntimeError):
    """A safe, user-facing reason a target could not be evaluated."""


# Two-pass crop-zoom (ProviderGrounder.locate): the crop window is this
# fraction of the frame in each dimension, centred on the first-pass point
# and clamped to the frame, then upscaled back to the frame's size so the
# target occupies ~2.5x more of the model's image. The second pass gets its
# own budget inside the Resolver's 15 s locate timeout; on timeout the
# first-pass point stands instead of the whole locate failing.
CROP_ZOOM_FRACTION = 0.4
CROP_ZOOM_TIMEOUT_S = 8.0
CROP_ZOOM_MIN_PX = 32  # a smaller crop is not a zoom worth a second call


def crop_box(point: tuple[int, int], width: int, height: int) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the crop-zoom window around `point` in a
    width x height frame, or None when the frame is too small to zoom."""
    w = round(width * CROP_ZOOM_FRACTION)
    h = round(height * CROP_ZOOM_FRACTION)
    if w < CROP_ZOOM_MIN_PX or h < CROP_ZOOM_MIN_PX or w >= width or h >= height:
        return None
    left = min(max(point[0] - w // 2, 0), width - w)
    top = min(max(point[1] - h // 2, 0), height - h)
    return left, top, left + w, top + h


def map_crop_point(
    point: tuple[int, int], box: tuple[int, int, int, int], crop_width: int, crop_height: int
) -> tuple[int, int]:
    """A point in the upscaled crop image, back in full-frame pixels."""
    left, top, right, bottom = box
    return (
        round(left + point[0] * (right - left) / crop_width),
        round(top + point[1] * (bottom - top) / crop_height),
    )


def crop_frame(frame: Frame, box: tuple[int, int, int, int]) -> Frame:
    """The crop of `frame` inside `box` (frame pixels), upscaled to the
    frame's own size. Raises on an undecodable frame; the caller falls back
    to the first-pass point. The crop is a subset of a frame the grounder
    already received, sent only to that same grounder."""
    from io import BytesIO

    from PIL import Image

    left, top, right, bottom = box
    with Image.open(BytesIO(frame.jpeg)) as img:
        img.load()
        # The JPEG's real size is the truth for cropping; the point and box
        # are in frame.width/height space, which a client could report
        # differently.
        sx, sy = img.width / frame.width, img.height / frame.height
        crop = img.crop((round(left * sx), round(top * sy), round(right * sx), round(bottom * sy)))
    if crop.width < 1 or crop.height < 1:
        raise ValueError("empty crop")
    crop = crop.convert("RGB").resize((frame.width, frame.height), Image.LANCZOS)
    buf = BytesIO()
    crop.save(buf, "JPEG", quality=85)
    return Frame(
        jpeg=buf.getvalue(),
        width=frame.width,
        height=frame.height,
        t=frame.t,
        seq=frame.seq,
        label=f"zoomed crop {box} of the screen",
        meta={"crop_zoom": list(box)},
    )


class ProviderGrounder:
    """Ask a vision model for one `click X Y` line on the newest frame.

    Works with `gemini-computer-use:<model>` (native computer-use actions on
    a 0-999 grid, mapped back to frame pixels by the adapter), any provider
    that takes images, and local servers (MLX via `mlx_vlm.server` or LM
    Studio) through `openai-compatible:` / `lmstudio:` specs.

    With `grounder_crop_zoom` on (the default) locate() runs a second,
    crop-zoom pass around the first point and falls back to that point if
    the second pass fails; see locate().
    """

    def __init__(self, spec: str, config):
        from ..providers import get_provider

        self.spec = spec
        self.provider = get_provider(spec, config)
        if getattr(self.provider, "supports_images", True) is False:
            raise GroundingUnavailable("configured grounder cannot read screenshots")
        self.name = spec
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        # config.grounder_crop_zoom (SAYCLICK_GROUNDER_CROP_ZOOM); a config
        # without the field (older doubles in tests) keeps the default.
        self.crop_zoom = bool(getattr(config, "grounder_crop_zoom", True))
        self.zoomed = 0  # second passes that refined the point
        self.zoom_fallbacks = 0  # second passes that failed; first point kept

    async def locate(self, target: str, frame: Frame) -> tuple[int, int] | None:
        """Full-frame point, refined by a crop-zoom second pass when enabled.

        The first pass is the rough locate. When it finds a point and
        crop-zoom is on, the crop around that point is upscaled and located
        again, and the refined point is mapped back to full-frame pixels.
        A second pass that errors, times out, or reports not found (the
        grammar carries no confidence score, so those are the low-confidence
        signals) keeps the first-pass point: zooming must never turn a
        usable point into a failure. Cancellation still propagates.
        """
        point = await self._locate_once(target, frame)
        if point is None or not getattr(self, "crop_zoom", True):
            return point
        box = crop_box(point, frame.width, frame.height)
        if box is None:
            return point
        try:
            zoomed = crop_frame(frame, box)
            async with asyncio.timeout(CROP_ZOOM_TIMEOUT_S):
                refined = await self._locate_once(target, zoomed, zoomed=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.zoom_fallbacks = getattr(self, "zoom_fallbacks", 0) + 1
            return point
        if refined is None:
            self.zoom_fallbacks = getattr(self, "zoom_fallbacks", 0) + 1
            return point
        mapped = map_crop_point(refined, box, zoomed.width, zoomed.height)
        if not (0 <= mapped[0] < frame.width and 0 <= mapped[1] < frame.height):
            self.zoom_fallbacks = getattr(self, "zoom_fallbacks", 0) + 1
            return point
        self.zoomed = getattr(self, "zoomed", 0) + 1
        return mapped

    async def _locate_once(self, target: str, frame: Frame, *, zoomed: bool = False) -> tuple[int, int] | None:
        from ..commands import GRID, NORM1000, coordinate_space, grid_to_frame

        grid = coordinate_space(self.provider) == NORM1000  # e.g. Gemini models point on a 0-1000 grid
        units = (
            f"on a 0-{GRID} grid (0 0 top-left, {GRID} {GRID} bottom-right)"
            if grid
            else f"in screenshot pixels (the screenshot is {frame.width}x{frame.height})"
        )
        where = "This screenshot is a zoomed-in crop of part of the screen. " if zoomed else ""
        prompt = (
            f"{where}Click the center of: {target}.\n"
            f'Reply with exactly one line `click X Y` {units}, or `say "not found"` if it is not visible.'
        )
        msgs = [
            Message("system", "You are a GUI grounding model. Output one command line only."),
            Message("user", prompt),
        ]
        text = ""
        self.calls += 1
        async for chunk in self.provider.stream(msgs, images=[frame], max_tokens=200):
            text += chunk
        t = getattr(self.provider, "timing", None)
        self.input_tokens += getattr(t, "input_tokens", 0) or 0
        self.output_tokens += getattr(t, "output_tokens", 0) or 0
        points = []
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("```")]
        if len(lines) == 1 and re.fullmatch(r'say\s+["\']not found["\']', lines[0], re.I):
            return None
        for line in lines:
            if grid:
                p = parse_line(line, width=GRID + 1, height=GRID + 1)
                p = grid_to_frame(p, frame.width, frame.height) if isinstance(p, Command) else p
            else:
                p = parse_line(line, width=frame.width, height=frame.height)
            if isinstance(p, Command) and p.verb == "click" and "x" in p.args:
                points.append((int(p.args["x"]), int(p.args["y"])))
        if len(lines) == 1 and len(points) == 1:
            return points[0]
        raise GroundingUnavailable("vision grounder returned no single usable target; check model compatibility")


AxQuery = Callable[[], Awaitable[list[dict] | None]]
AX_POLL_S = 0.25


class Resolver:
    """Tiers: AX fuzzy match (free, ms) -> a choice question over the numbered
    AX table (Decisions API, text only) -> pixel grounder on the frame."""

    def __init__(
        self,
        ax_query: AxQuery | None,
        grounder: ProviderGrounder | None,
        frame: Callable[[], Frame | None],
        chooser=None,
        max_choices: int = 40,
        *,
        elements: ElementStore | None = None,
        ring: FrameRing | None = None,
        context: Callable[[Frame], tuple] | None = None,
        usable: Callable[[Frame], bool] | None = None,
    ):
        self.ax_query = ax_query
        self.elements = elements
        self.ring = ring  # a changed frame wakes a pending AX retry
        self.grounder = grounder
        self.frame = frame
        self.chooser = chooser  # a Decider; None disables the choice tier
        self.max_choices = max_choices
        self.context = context
        self.usable = usable
        self.stats = {"ax": 0, "ax_choice": 0, "grounder": 0, "miss": 0}
        self.grounder_error: str | None = None

    def _snapshot(self, frame: Frame | None) -> tuple | None:
        return self.context(frame) if self.context is not None and frame is not None else None

    def _usable(self, frame: Frame | None) -> bool:
        return self.usable is None or (frame is not None and self.usable(frame))

    async def _ready_frame(self) -> Frame | None:
        frame = self.frame()
        if not self._usable(frame) and self.ring is not None:
            await self.ring.wait_for(lambda f: self._usable(f), timeout=1.2)
            frame = self.frame()
        return frame if self._usable(frame) else None

    def _still_current(self, context: tuple | None) -> bool:
        latest = self.frame()
        return self._usable(latest) and (self.context is None or self._snapshot(latest) == context)

    def _found(
        self, c: dict, via: str, t0: float, score: float, frame: Frame | None = None, context: tuple | None = None
    ) -> Found:
        return Found(
            int(c["x"] + c["w"] / 2),
            int(c["y"] + c["h"] / 2),
            describe(c),
            via,
            (time.perf_counter() - t0) * 1000,
            score,
            c.get("role", ""),
            frame=frame,
            context=context,
        )

    async def _choose(self, target: str, cands: list[dict]) -> dict | None:
        from ..decide.base import Question

        usable = [c for c in cands if c.get("enabled") is not False and c.get("w", 0) > 0 and c.get("h", 0) > 0][
            : self.max_choices
        ]
        if not usable:
            return None
        # Reading order, numbered, so "second" and "below X" are answerable.
        usable.sort(key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0)))
        options = [
            f"{i + 1}. {describe(c)}" + (f" = {c['value'][:40]!r}" if c.get("value") else "")
            for i, c in enumerate(usable)
        ]
        options.append("none of these")
        q = Question(
            name="target",
            kind="choice",
            instructions=f"Elements of the app on screen, in reading order (top to bottom). Which one does the user mean by: {target!r}? Choose none of these if the label, role, or location is ambiguous.",
            options=options,
        )
        try:
            async with asyncio.timeout(6):
                answers = await self.chooser.decide([q])
        except Exception:
            return None
        a = answers[0] if answers else None
        if a is None or not a.choice or a.choice == "none of these":
            return None
        p = (a.probabilities or {}).get(a.choice, a.confidence if a.confidence is not None else 1.0)
        if p is not None and p < 0.7:
            return None
        return usable[options.index(a.choice)] if a.choice in options else None

    async def _matching_table(self, target: str, previous: ElementTable | None) -> None:
        while True:
            previous = await self.elements.next_table(previous)
            if match_ax(target, list(previous.elements.values())):
                return

    async def _wait_for_retry(self, target: str, previous: ElementTable | None, delay: float, seq: int) -> None:
        """Wait up to `delay` for a reason to query AX again: a pushed table
        that matches (never act on its coordinates) or a changed screen frame
        after `seq` (public #71: the control usually appears with the frame,
        so the retry runs then instead of at the end of a fixed delay)."""
        waits = []
        if self.elements is not None:
            waits.append(self._matching_table(target, previous))
        if self.ring is not None:
            waits.append(self.ring.wait_for(lambda f: f.seq > seq and f.changed, timeout=delay))
        if not waits:
            await asyncio.sleep(delay)
            return
        tasks = [asyncio.ensure_future(w) for w in waits]
        try:
            # The table can be truncated or the client may not push one: the delay still bounds the wait.
            await asyncio.wait(tasks, timeout=delay, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def find(self, target: str, *, wait_s: float = 1.5) -> Found | None:
        """AX first (retrying briefly: the element may be about to appear),
        then the grounder."""
        t0 = time.perf_counter()
        deadline = t0 + wait_s
        cands: list[dict] | None = None
        ax_frame: Frame | None = None
        ax_context: tuple | None = None
        while self.ax_query is not None:
            # A table can arrive while the client is answering ax.query.
            previous = self.elements.latest if self.elements is not None else None
            seq = self.ring.seq if self.ring is not None else 0  # a frame during the query wakes the retry
            ax_frame = await self._ready_frame()
            if self.usable is not None and ax_frame is None:
                break
            ax_context = self._snapshot(ax_frame)
            try:
                cands = await self.ax_query()
            except Exception:
                cands = None  # inaccessible AX must not prevent visual grounding
            if not self._still_current(ax_context):
                cands = []  # an app/display/hold transition invalidated this read
            if cands is None:  # client cannot answer AX queries
                break
            m = match_ax(target, cands)
            if m:
                c, s = m
                self.stats["ax"] += 1
                return self._found(c, "ax", t0, s, ax_frame, ax_context)
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            await self._wait_for_retry(target, previous, min(AX_POLL_S, remaining), seq)
        if (
            cands
            and self.chooser is not None
            and getattr(self.chooser, "offline", False) is not True
            and "tab" not in words(target)
        ):
            c = await self._choose(target, cands)
            if c is not None and self._still_current(ax_context):
                self.stats["ax_choice"] += 1
                return self._found(c, "ax+choice", t0, 0.8, ax_frame, ax_context)
        frame = await self._ready_frame()
        visual_context = self._snapshot(frame)
        if self.grounder is not None and frame is not None:
            try:
                async with asyncio.timeout(15):
                    pt = await self.grounder.locate(target, frame)
            except GroundingUnavailable:
                raise
            except TimeoutError:
                raise GroundingUnavailable(
                    "vision grounder timed out; check the current screen and connection"
                ) from None
            except Exception:
                raise GroundingUnavailable(
                    "vision grounder failed; check model image support, API key and access"
                ) from None
            if pt and self._still_current(visual_context) and 0 <= pt[0] < frame.width and 0 <= pt[1] < frame.height:
                self.stats["grounder"] += 1
                return Found(
                    pt[0],
                    pt[1],
                    target,
                    f"grounder:{self.grounder.name}",
                    (time.perf_counter() - t0) * 1000,
                    0.7,
                    frame=frame,
                    context=visual_context,
                )
        if self.grounder_error:
            raise GroundingUnavailable(self.grounder_error)
        self.stats["miss"] += 1
        return None
