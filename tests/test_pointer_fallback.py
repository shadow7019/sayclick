"""Dexter without a separately configured server, and the grounder fallback.

Plain `pointer = "dexter"` means a dexter-server on this Mac at the
documented local port. When Dexter is unreachable and has not acted, a
simple click falls back to the VLM grounder -- only a grounder the user
named or a local one, never a new cloud recipient by default.
"""

import asyncio

import pytest

from sayclick.capture.ring import FrameRing
from sayclick.cli import pointer_check
from sayclick.config import Config
from sayclick.point import (
    DEFAULT_DEXTER_URL,
    FallbackPointer,
    GrounderPointer,
    PointerError,
    get_pointer,
    grounder_fallback_spec,
    pointer_url,
)
from sayclick.point.dexter import DexterPointer, PointResult
from sayclick.types import Frame


def ring():
    r = FrameRing()
    r.push(Frame(b"\xff\xd8jpeg", 1000, 800, 0.0), seq=1)
    return r


class FakePrimary:
    name = "dexter"

    def __init__(self, result):
        self.result = result
        self.calls = []

    async def point(self, instruction, **kwargs):
        self.calls.append(instruction)
        return self.result


class FakeGrounder:
    name = "fake:grounder"

    def __init__(self, point=(540, 440)):
        self.point = point
        self.calls = []

    async def locate(self, target, frame):
        self.calls.append((target, frame.width, frame.height))
        if isinstance(self.point, BaseException):
            raise self.point
        return self.point


def fallback_pointer(primary_result, grounder=None, guard=None):
    grounder = grounder or FakeGrounder()
    return FallbackPointer(FakePrimary(primary_result), GrounderPointer(lambda: grounder, guard=guard)), grounder


def run(pointer, instruction='Click the "Apply" button', dispatch=None, **kwargs):
    sent = []

    async def default_dispatch(line):
        sent.append(line)
        return True

    result = asyncio.run(pointer.point(instruction, frames=ring(), dispatch=dispatch or default_dispatch, **kwargs))
    return result, sent


DOWN = PointResult("error", "cannot reach dexter-server at ws://127.0.0.1:8770/ws: ConnectionRefusedError")


# ------------------------------------------------------------------ default endpoint
def test_plain_dexter_means_the_local_default_endpoint():
    assert DEFAULT_DEXTER_URL == "ws://127.0.0.1:8770/ws"
    assert pointer_url("dexter", Config()) == DEFAULT_DEXTER_URL
    assert pointer_url("dexter", Config(dexter_url="ws://127.0.0.1:9000/ws")) == "ws://127.0.0.1:9000/ws"
    assert pointer_url("dexter:ws://127.0.0.1:9001/ws", Config(dexter_url="ws://127.0.0.1:9000/ws")) == (
        "ws://127.0.0.1:9001/ws"
    )
    pointer = get_pointer("dexter", Config())
    assert isinstance(pointer, DexterPointer) and pointer.url == DEFAULT_DEXTER_URL


def test_fallback_needs_a_named_or_local_grounder():
    # The built-in hosted default was never chosen by this user: no fallback,
    # so frames gain no new cloud recipient when the local server is down.
    assert grounder_fallback_spec(Config()) is None
    assert isinstance(get_pointer("dexter", Config()), DexterPointer)

    named = Config()
    named.named = frozenset({"grounder"})
    assert grounder_fallback_spec(named) == named.grounder
    assert isinstance(get_pointer("dexter", named), FallbackPointer)

    local = Config(grounder="lmstudio:qwen3-vl")  # loopback by default
    assert grounder_fallback_spec(local) == "lmstudio:qwen3-vl"
    assert isinstance(get_pointer("dexter", local), FallbackPointer)

    assert grounder_fallback_spec(Config(grounder="")) is None  # AX only: nothing to fall back to


# ------------------------------------------------------------------ fallback behaviour
def test_a_down_dexter_falls_back_to_a_grounder_click():
    pointer, grounder = fallback_pointer(DOWN)
    result, sent = run(pointer)
    assert result.status == "done"
    assert sent == ["click 540 440"]  # through the caller's dispatch (the gate)
    assert grounder.calls == [('the "Apply" button', 1000, 800)]
    assert "dexter unavailable" in result.detail and "grounder fallback" in result.detail

    pointer, _ = fallback_pointer(DOWN)
    result, sent = run(pointer, stop_after_press=True)  # dry-run posture
    assert result.status == "pressed" and sent == ["click 540 440"]


def test_no_fallback_when_dexter_acted_or_refused_the_frame():
    done, grounder = fallback_pointer(PointResult("done", steps=3, lines=["click 1 2"]))
    result, sent = run(done)
    assert result.status == "done" and sent == [] and grounder.calls == []

    acted, grounder = fallback_pointer(PointResult("error", "connection lost", lines=["click 1 2"]))
    result, sent = run(acted)
    assert result.status == "error" and sent == [] and grounder.calls == []

    guarded, grounder = fallback_pointer(PointResult("error", "frame guard: lit outside the box"))
    result, sent = run(guarded)
    assert result.status == "error" and sent == [] and grounder.calls == []


@pytest.mark.parametrize(
    "instruction",
    ["Double click the file", "Right click the row", "Drag the slider to the right", "Scroll down"],
)
def test_only_a_simple_click_falls_back(instruction):
    pointer, grounder = fallback_pointer(DOWN)
    result, sent = run(pointer, instruction)
    assert result.status == "error" and "cannot reach" in result.detail
    assert sent == [] and grounder.calls == []


def test_a_failed_fallback_keeps_dexters_error():
    pointer, _ = fallback_pointer(DOWN, FakeGrounder(point=None))
    result, sent = run(pointer)
    assert result.status == "error" and sent == []
    assert "cannot reach" in result.detail and "did not find" in result.detail

    pointer, _ = fallback_pointer(DOWN, FakeGrounder(point=RuntimeError("no key")))
    result, sent = run(pointer)
    assert result.status == "error" and "cannot reach" in result.detail


def test_the_frame_guard_runs_before_the_grounder_sees_the_frame():
    def guard(jpeg):
        raise ValueError("lit outside the box")

    pointer, grounder = fallback_pointer(DOWN, guard=guard)
    result, sent = run(pointer)
    assert result.status == "error" and sent == [] and grounder.calls == []


def test_a_refused_fallback_click_is_stopped_not_done():
    pointer, _ = fallback_pointer(DOWN)

    async def refuse(line):
        return False

    result, _ = run(pointer, dispatch=refuse)
    assert result.status == "stopped"


# ------------------------------------------------------------------ doctor
def test_doctor_names_the_local_default_and_the_fallback():
    line, fix = pointer_check(Config())
    assert "SAYCLICK_POINTER=dexter" in line and "127.0.0.1:8770" in line and fix is None

    async def down(url, key):
        raise PointerError("cannot reach it")

    line, fix = pointer_check(Config(pointer="dexter"), probe=down)
    assert "NOT REACHABLE" in line and "dexter-server serve" in fix
    assert "No grounder fallback" in fix  # unnamed hosted default grounder

    named = Config(pointer="dexter")
    named.named = frozenset({"grounder"})
    line, fix = pointer_check(named, probe=down)
    assert "fall back to the grounder" in fix

    async def up(url, key):
        return "model dexter-1-0.8b, 30 Hz, handshake 4 ms"

    line, fix = pointer_check(named, probe=up)
    assert "ok, model" in line and "fall back to the grounder" in line and fix is None


@pytest.mark.parametrize("instruction", ["Press return", "Press Escape", "Click and drag the slider"])
def test_keyboard_and_drag_instructions_never_fall_back(instruction):
    pointer, grounder = fallback_pointer(DOWN)
    result, sent = run(pointer, instruction)
    assert result.status == "error" and sent == [] and grounder.calls == []


def test_fallback_cancellation_and_dispatch_failure():
    pointer, _ = fallback_pointer(DOWN, FakeGrounder(point=asyncio.CancelledError()))
    with pytest.raises(asyncio.CancelledError):
        run(pointer)

    pointer, _ = fallback_pointer(DOWN)

    async def boom(line):
        raise RuntimeError("client gone")

    result, _ = run(pointer, dispatch=boom)
    assert result.status == "stopped"
