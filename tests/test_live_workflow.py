"""Cross-lane continuity with a scripted planner and a recording executor."""

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image

from sayclick.decide.local import LocalDecider
from sayclick.live.base import LiveEvent
from sayclick.types import Frame
from test_brain import DISPLAY, _clicks, _live
from test_live import local_session


@pytest.mark.parametrize("mode", ["standard", "live", "toggle", "pause", "stop_paused"])
def test_38_selections_and_advances_have_one_owner(mode):
    async def run():
        session, _ = local_session()
        expected = [line for i in range(38) for line in (f"click {100 + i * 7} 100", f"click 600 {200 + i}")]
        script = [line + "\n" for line in expected] + ['done "finished"\n', 'done "Verified: 38 complete"\n']
        planner, _, backend, _ = _live(script, max_turns=len(script))
        planner.decider = LocalDecider()
        session.brain = lambda *args, **kwargs: planner
        session.ring = planner.ring
        session.clock = planner.clock
        execute = planner.executor.execute
        actions, agents = [], []

        def push():
            buf = BytesIO()
            Image.new("RGB", (1280, 831), (len(actions) * 3, 0, 0)).save(buf, "JPEG")
            session.ring.push(Frame(buf.getvalue(), 1280, 831, session.clock.now(), display=DISPLAY))

        async def record(cmd, frame):
            result = await execute(cmd, frame)
            if cmd.raw.startswith("done "):
                return result
            actions.append(cmd.raw)
            push()
            if mode in {"pause", "stop_paused"} and len(actions) == 9:
                await session.receive(json.dumps({"type": "task.pause", "data": {"task_id": session.current}}))
            if mode == "toggle" and len(actions) in (5, 21, 55):
                await session.live_stop()
                await session.live_start()
                agents.append(session.live)
            if session.live:
                session.live.feed_audio(bytes(960))
                await session.live._on_event(LiveEvent("activity", active=True))
                await session.live._on_event(LiveEvent("activity", active=False))
                # Let each connection deliver its first media before the next toggle.
                async with asyncio.timeout(3):
                    while not (session.live.metrics.audio_s and session.live.metrics.frames_sent):
                        await asyncio.sleep(0.005)
            return result

        planner.executor.execute = record
        push()
        objective = "Complete all 38 items, selecting and advancing once each"
        try:
            if mode == "standard":
                task = await session.start(objective)
            else:
                await session.live_start()
                agents.append(session.live)
                task = await session.live.tool_task("delegate", objective)
            job = session.job
            async with asyncio.timeout(15):
                if mode in {"pause", "stop_paused"}:
                    while planner.phase != "paused":
                        await asyncio.sleep(0.005)
                    status = await session.call("task_status", id=task["task_id"])
                    assert status["paused"] and status["phase"] == "paused"
                    await session.live_stop()
                    assert len(actions) == 9 and not job.done()
                    if mode == "stop_paused":
                        await session.stop()
                        status = await session.call("task_status", id=task["task_id"])
                        assert status["outcome"] == "stopped" and job.done() and _clicks(backend) == 9
                        return
                    with pytest.raises(ValueError):
                        await session.receive(
                            json.dumps({"type": "task.resume", "data": {"task_id": task["task_id"] + 1}})
                        )
                    assert not planner.resume_gate.is_set()
                    await session.receive(json.dumps({"type": "task.resume", "data": {"task_id": task["task_id"]}}))
                    push()
                await job
            status = await session.call("task_status", id=task["task_id"])
            assert status["outcome"] == "completed", status
            assert status["phase"] == "completed" and status["progress"]["turn"] == 78
            assert session.job is job and actions == expected and _clicks(backend) == 76
            assert all(a.metrics.audio_s > 0 and a.metrics.frames_sent > 0 for a in agents)
        finally:
            await session.close()

    asyncio.run(run())
