"""Synthetic perception and task supervision contracts."""

import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from PIL import Image

from sayclick.brain import labels
from sayclick.live.agent import diff_box
from sayclick.live.resolve import match_ax
from sayclick.tasks.progress import ProgressHistory
from sayclick.types import Frame


def test_selection_changes_survive_color_and_scale():
    for before, after, size in [("white", "black", 2), ((255, 0, 0), (0, 130, 0), 40)]:
        image = Image.new("RGB", (1280, 800), before)
        changed = image.copy()
        box = (1280 - size, 800 - size, 1280, 800)
        changed.paste(after, box)
        fraction, region = diff_box(image, changed)
        assert region == box and fraction == size**2 / (1280 * 800)
        assert diff_box(image, image) == (0, None)


def test_prefix_is_not_an_action_label():
    button = dict(role="AXButton", x=0, y=0, w=80, h=32, title="Send")
    assert match_ax("sender button", [button]) is None
    assert match_ax("send button", [button])[0] is button


def test_ocr_requires_identical_pixels_and_mapping(monkeypatch):
    async def run():
        read = AsyncMock(side_effect=["", "a", "b", "c", "d", "e"])
        monkeypatch.setattr(labels, "centers", read)
        cache = labels.LabelCache()
        frame = Frame(b"one", 100, 100, 0)
        assert not await cache.read(frame, False)
        assert await cache.read(frame, False) == "a"
        frame.seq += 1
        assert await cache.read(frame, False) == "a"
        assert await cache.read(frame, True) == "b"
        frame.width = 200
        assert await cache.read(frame, True) == "c"
        frame.jpeg = b"two"
        assert await cache.read(frame, True) == "d"
        assert await labels.LabelCache().read(frame, True) == "e"
        assert cache.hits == 1

    asyncio.run(run())


def test_progress_is_bounded_private_and_cleared_on_restart():
    history = ProgressHistory()
    planner = NS(phase="verifying", timings=[NS(command="type SECRET", app_response_t=1)])
    for i in range(65):
        history.finish(i, planner, "unverified")
    assert len(history.entries) == 64 and 0 not in history.entries
    row = dict(task_id=64, state="stopped", outcome="stopped")
    history.describe(row)
    assert row["phase"] == "failed" and row["progress"]["screen_responses"] == 1
    assert "SECRET" not in repr(history.entries)
    history.restart(64)
    assert 64 not in history.entries


def test_late_positive_verdict_is_rechecked_without_replaying_input():
    from test_brain import _live

    async def run(always_changes):
        brain, _, backend, _ = _live('done "test"')
        brain.task = "check result"
        frames = []

        async def decide(*args, images, **kwargs):
            frames.append(images[0].seq)
            if len(frames) == 1 or always_changes:
                brain.ring.push(Frame(b"new", 1280, 831, brain.clock.now()))
            return [NS(probability=1 if len(frames) == 1 else 0, backend="test", latency_ms=1)]

        brain._decide = decide
        assert await brain._verify_done("finished") == (None if always_changes else 0)
        assert len(set(frames)) == 2 and not backend.posted

    asyncio.run(run(False))
    asyncio.run(run(True))


def test_remap_invalidates_same_pixels_but_heartbeat_does_not():
    from sayclick.capture.evidence import Observation
    from sayclick.capture.ring import FrameRing

    ring = FrameRing()
    first = ring.push(Frame(b"same", 100, 80, 0))
    snap = Observation.read(first, "App", ring)
    new = ring.push(Frame(first.jpeg, 100, 80, 1, changed=False))
    assert snap.current(ring, "App") and not snap.current(ring, "Other")
    new.meta["display"] = 2
    assert not snap.current(ring, "App")
