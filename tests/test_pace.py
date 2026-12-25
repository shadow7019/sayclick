"""Action speed (`pace`): the pause before each pointer/typing command.

Skydive's Deliberate/Balanced/Fast dial: the brain waits before posting an
acting command so the user can watch a step land. "fast" (no pause) is the
default; a client picks balanced/deliberate in session.create (`pace`).
"""

import asyncio

import pytest

from sayclick.commands import parse_line
from sayclick.config import Config
from sayclick.server.dispatch import PACE_SPEEDS, WireSink
from sayclick.server.session import Session


def test_create_validates_pace():
    async def run():
        session = Session(Config())
        try:
            assert session.pace == "fast"
            for pace in PACE_SPEEDS:
                await session.create({"modes": ["dry-run"], "mode": "dry-run", "pace": pace})
                assert session.pace == pace
            for bad in ("snail", 3, None if False else True):
                with pytest.raises(ValueError):
                    await session.create({"modes": ["dry-run"], "mode": "dry-run", "pace": bad})
        finally:
            await session.close()

    asyncio.run(run())


def test_pace_absent_from_create_keeps_fast():
    async def run():
        session = Session(Config())
        try:
            await session.create({"modes": ["dry-run"], "mode": "dry-run"})
            assert session.pace == "fast"
        finally:
            await session.close()

    asyncio.run(run())


def test_pace_waits_before_acting_commands_only():
    async def run():
        s = Session(Config())
        try:
            s.mode = "background"
            s.cmd_id = "c_1"
            s.pace = "balanced"
            waited = []

            async def record(_):
                waited.append(1)

            s.pace_sleep = record
            sink = WireSink(s)
            await sink.execute(parse_line("click 10 20"), None)
            assert len(waited) == 1
            await sink.execute(parse_line('type "hi"'), None)
            assert len(waited) == 2
            await sink.execute(parse_line('say "hi"'), None)
            assert len(waited) == 2  # speaking is not acting
            s.pace = "fast"
            await sink.execute(parse_line("click 10 20"), None)
            assert len(waited) == 2  # fast: no pause
        finally:
            s.tasks.close()

    asyncio.run(run())


def test_pace_never_waits_in_dry_run():
    async def run():
        s = Session(Config())
        try:
            s.mode = "dry-run"
            s.cmd_id = "c_1"
            s.pace = "deliberate"
            waited = []

            async def record(_):
                waited.append(1)

            s.pace_sleep = record
            sink = WireSink(s)
            await sink.execute(parse_line("click 10 20"), None)
            assert waited == []
        finally:
            s.tasks.close()

    asyncio.run(run())
