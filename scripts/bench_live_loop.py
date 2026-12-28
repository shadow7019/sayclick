"""Measure local scheduling with synthetic JPEGs. Run with PYTHONPATH=tests:src."""

import asyncio
import json
import resource
import statistics
import sys
import time
from io import BytesIO

from PIL import Image
from test_live import jpeg, local_session

from sayclick.types import Frame


async def trial(live, changing):
    session, _ = local_session()
    if live:
        await session.live_start()
        # Deliberately stress every input frame, independent of provider limits.
        session.live.frame_gap = lambda: 0
    white = BytesIO()
    Image.new("RGB", (1280, 831), "white").save(white, "JPEG")
    data = [jpeg(), white.getvalue() if changing else jpeg()]
    gaps = []
    start = time.perf_counter()
    cpu = time.process_time()
    try:
        for i in range(60):
            session.ring.push(Frame(data[i % 2], 1280, 831, session.clock.now()))
            end = time.perf_counter() + 0.033
            while time.perf_counter() < end:
                tick = time.perf_counter()
                await asyncio.sleep(0.002)
                gaps.append((time.perf_counter() - tick - 0.002) * 1000)
        metrics = session.live.metrics if live else None
        print(
            json.dumps(
                {
                    "live": live,
                    "changing": changing,
                    "p95_ms": round(statistics.quantiles(gaps, n=20)[18], 3),
                    "max_ms": round(max(gaps), 3),
                    "cpu_s": round(time.process_time() - cpu, 3),
                    "wall_s": round(time.perf_counter() - start, 3),
                    "process_peak_mb": round(
                        resource.getrusage(0).ru_maxrss / (1e6 if sys.platform == "darwin" else 1024), 2
                    ),
                    "sent": metrics.frames_sent if metrics else None,
                    "skipped": metrics.frames_skipped if metrics else None,
                }
            ),
            flush=True,
        )
    finally:
        await session.close()


if __name__ == "__main__":
    for changing in (False, True):
        for live in (False, True) * 3:
            asyncio.run(trial(live, changing))
