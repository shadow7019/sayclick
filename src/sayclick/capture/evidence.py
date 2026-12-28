"""Immutable observation identity across asynchronous perception and verification."""

from dataclasses import dataclass

from ..types import Frame


def geometry(frame: Frame):
    display = frame.display
    return (
        frame.width,
        frame.height,
        (display.display_id, display.x, display.y, display.width_pt, display.height_pt, display.scale)
        if display is not None
        else None,
        frame.meta.get("display"),
        repr(frame.meta.get("region")),
        frame.meta.get("scale"),
        frame.meta.get("hold_generation"),
    )


@dataclass(frozen=True)
class Observation:
    mapping: tuple
    app: str | None
    changes: int

    @classmethod
    def read(cls, frame, app, ring):
        return cls(geometry(frame), app, getattr(ring, "changes", 0))

    def current(self, ring, app):
        newest = ring.newest()
        return newest is not None and self == self.read(newest, app, ring)
