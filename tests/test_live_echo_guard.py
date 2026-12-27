"""The echo guard: while the agent's own voice is going out, the microphone
hears it again — a half-duplex backend must not be fed that audio, or the
model answers its own words (the duplicate acknowledgment, and the loop the
user hears). Full-duplex backends keep the mic: barge-in has to work."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sayclick.clock import SessionClock
from sayclick.live.agent import NOT_PLAYING, LiveAgent
from sayclick.live.fake import FakeLiveBackend

from test_live import tone


@asynccontextmanager
async def _pump(agent):
    task = asyncio.create_task(agent._audio())
    try:
        yield
    finally:
        agent.audio_q.put_nowait(None)
        await task


class _SpyBackend(FakeLiveBackend):
    """Records what the pump sends: nothing else matters here."""

    def __init__(self):
        super().__init__()
        self.sent = []

    async def send_audio(self, pcm: bytes, rate: int) -> None:
        self.sent.append(pcm)


class _DuplexBackend(_SpyBackend):
    full_duplex = True


def _agent(backend):
    s = SimpleNamespace(ring=None, clock=SessionClock(), live=None, emit=AsyncMock(), emit_media=AsyncMock())
    return LiveAgent(s, backend, None, None), s


def test_half_duplex_drops_the_mic_while_playing():
    async def run():
        b = _SpyBackend()
        agent, s = _agent(b)
        async with _pump(agent):
            # Sayclick is speaking now (playback ends in 0.25 s of clock time).
            agent.playing_until = s.clock.now() + 0.25
            agent.feed_audio(tone(0.05))
            await asyncio.sleep(0.05)
            assert b.sent == []  # our own voice: never sent
            # Playback plus the guard's slack has to pass before the mic opens.
            await asyncio.sleep(0.25 + 1.1)
            agent.feed_audio(tone(0.05))
            await asyncio.sleep(0.05)
            assert len(b.sent) == 1

    asyncio.run(run())


def test_mic_flows_when_nothing_plays():
    async def run():
        b = _SpyBackend()
        agent, _ = _agent(b)
        agent.playing_until = NOT_PLAYING
        async with _pump(agent):
            agent.feed_audio(tone(0.05))
            await asyncio.sleep(0.05)
            assert len(b.sent) == 1

    asyncio.run(run())


def test_full_duplex_keeps_the_mic_while_playing():
    """Barge-in works while the agent speaks: audio still reaches the model."""

    async def run():
        b = _DuplexBackend()
        agent, s = _agent(b)
        async with _pump(agent):
            agent.playing_until = s.clock.now() + 0.25
            agent.feed_audio(tone(0.05))
            await asyncio.sleep(0.05)
            assert len(b.sent) == 1

    asyncio.run(run())
