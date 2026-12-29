"""Optional on-device grounding from the same masked JPEG sent to the planner."""

import asyncio
import json
import sys
import threading
from functools import cache

_busy = threading.Lock()


@cache
def _vision():
    import objc
    import Quartz  # noqa: F401  # register CGRect

    objc.loadBundle("Vision", {}, bundle_path="/System/Library/Frameworks/Vision.framework", scan_classes=False)
    objc.registerMetaDataForSelector(
        b"VNImageRequestHandler", b"performRequests:error:", {"arguments": {3: {"type_modifier": b"o"}}}
    )
    return objc.lookUpClass("VNRecognizeTextRequest"), objc.lookUpClass("VNImageRequestHandler")


def _read(jpeg):
    import Foundation
    import objc

    with objc.autorelease_pool():
        request, handler = _vision()
        req = request.alloc().init()
        req.setRecognitionLevel_(0)
        data = Foundation.NSData.dataWithBytes_length_(jpeg, len(jpeg))
        reader = handler.alloc().initWithData_options_(data, Foundation.NSDictionary.dictionary())
        ok, _ = reader.performRequests_error_([req], None)
        rows = []
        if ok:
            for obs in req.results() or []:
                candidates = obs.topCandidates_(1)
                if not candidates or candidates[0].confidence() < 0.7:
                    continue
                label = " ".join(candidates[0].string().split())
                box = obs.boundingBox()
                if 0 < len(label) <= 48 and box.size.width < 0.5:
                    rows.append((label, box.origin.x + box.size.width / 2, 1 - box.origin.y - box.size.height / 2))
                    if len(rows) == 60:
                        break
        return rows


def _centers(frame, normalized):
    if not _busy.acquire(blocking=False):
        return ""
    try:
        w, h = (1000, 1000) if normalized else (frame.width, frame.height)
        rows = [
            [round(x * w), round(y * h), label]
            for label, x, y in _read(frame.jpeg)
            if 0 <= round(x * w) < w and 0 <= round(y * h) < h
        ]
        return "\nVisible text centers [X,Y,text] " + json.dumps(rows, ensure_ascii=False) if rows else ""
    finally:
        _busy.release()


def _rows(frame):
    """(label, centre_x, centre_y) in frame pixels; [] while OCR is busy."""
    if not _busy.acquire(blocking=False):
        return []
    try:
        return [
            (label, round(x * frame.width), round(y * frame.height))
            for label, x, y in _read(frame.jpeg)
            if 0 <= round(x * frame.width) < frame.width and 0 <= round(y * frame.height) < frame.height
        ]
    finally:
        _busy.release()


async def rows(frame):
    """OCR label centres as data, for callers that place marks themselves
    (brain/som.py) instead of handing the planner the formatted string."""
    if sys.platform != "darwin":
        return []
    try:
        async with asyncio.timeout(1.0):
            return await asyncio.to_thread(_rows, frame)
    except Exception:
        return []


async def centers(frame, normalized):
    if sys.platform != "darwin":
        return ""
    try:
        async with asyncio.timeout(1.0):
            return await asyncio.to_thread(_centers, frame, normalized)
    except Exception:
        # Unsupported OS, unavailable Vision service or bad frame. Keep visual planning.
        return ""


class LabelCache:
    """One successful masked OCR result per planner. Never serialize to frame metadata."""

    def __init__(self):
        self.key = None
        self.value = ""
        self.hits = 0

    async def read(self, frame, normalized):
        key = (frame.jpeg, frame.width, frame.height, normalized)
        if key == self.key:
            self.hits += 1
            return self.value
        self.key, self.value = None, ""
        value = await centers(frame, normalized)
        if value:
            self.key, self.value = key, value
        return value
