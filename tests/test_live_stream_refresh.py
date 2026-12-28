"""Synthetic frame pacing: same pixels on a new app must be sent as a full frame."""

import asyncio
from io import BytesIO
from types import SimpleNamespace as NS

from PIL import Image

from sayclick.live.agent import LiveAgent, LiveMetrics
from sayclick.live.recovery import ActionRecovery
from sayclick.types import Frame


def test_full_frame_on_context_change_and_new_user_request():
    class EndOfFixture(Exception):
        pass

    buf = BytesIO()
    Image.new("RGB", (32, 24), "white").save(buf, "JPEG")
    jpeg = buf.getvalue()

    class Ring:
        index = -1

        async def wait_for(self, predicate, timeout):
            self.index += 1
            if self.index >= 5:
                raise EndOfFixture()
            # Same pixels throughout; app changes at index 2, frame 3 is stale,
            # and a fresh user request is received before frame 4.
            if self.index == 4:
                agent._full_refresh_epoch += 1
            return self.newest()

        def newest(self):
            return Frame(jpeg, 32, 24, 10.0, seq=self.index + 1)

    class Backend:
        prefers_crops = True

        async def send_frame(self, frame, note=""):
            sent.append((frame.seq, note))
            return True

    sent = []
    ring = Ring()
    agent = NS(
        s=NS(ring=ring),
        backend=Backend(),
        frame_gap=lambda: 0,
        _ref_context=lambda f: ("Safari" if f.seq < 3 else "Notes",),
        _target_frame_usable=lambda f: f.seq != 4,
        _full_refresh_epoch=0,
        metrics=LiveMetrics(),
    )

    async def run():
        try:
            await LiveAgent._frames(agent)
        except EndOfFixture:
            pass

    asyncio.run(run())
    assert sent == [(1, ""), (3, ""), (5, "")]
    assert agent.metrics.frames_skipped == 2


def test_typed_request_reserves_planner_ownership():
    agent = NS(_recovery=ActionRecovery(), _full_refresh_epoch=0)
    prior = agent._recovery
    LiveAgent.external_request(agent)
    assert agent._recovery is not prior and agent._recovery.external
    assert agent._full_refresh_epoch == 1


def test_hold_during_frame_decode_prevents_transmission(monkeypatch):
    import threading
    from unittest.mock import AsyncMock
    from sayclick.live import agent as module
    from test_live import local_session

    async def run():
        session, _ = local_session()
        backend = NS(prefers_crops=False, send_frame=AsyncMock())
        agent = LiveAgent(session, backend, None, None)
        agent.frame_gap = lambda: 0
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = threading.Event()
        original = module._prepare_frame

        def slow_decode(*args):
            loop.call_soon_threadsafe(started.set)
            assert release.wait(2)
            return original(*args)

        monkeypatch.setattr(module, "_prepare_frame", slow_decode)
        pump = asyncio.create_task(agent._frames())
        try:
            async with asyncio.timeout(1):
                await started.wait()
                session.frames_held = "private"
                release.set()
                while not agent.metrics.frames_skipped:
                    await asyncio.sleep(0.001)
            backend.send_frame.assert_not_awaited()
        finally:
            release.set()
            pump.cancel()
            await asyncio.gather(pump, return_exceptions=True)
            await session.close()

    asyncio.run(run())
