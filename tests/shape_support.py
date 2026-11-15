"""Helpers shared by the shape tests: a toy shape kind and scene rendering."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import ClassVar, Self

from PySide6.QtCore import QPointF, QRectF, Qt, SignalInstance
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap, QPolygonF

from battlemap_manager.model import DisplayGeometry, Size
from battlemap_manager.overlays import Audience, Overlay, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import GenericShape, ShapeStyle
from battlemap_manager.shapes.grid import snap_cell_center
from battlemap_manager.view import paint_scene

# One cell is 40 logical pixels with this picture width on a 1920 px wide screen.
CELL_GEOMETRY = DisplayGeometry(1920, 2.54 * 1920 / 40)
MAP_SIZE = Size(400, 300)


@dataclass(frozen=True)
class DiamondShape(GenericShape):
    """A shape kind defined outside the package, to prove that new kinds need no other code."""

    kind: ClassVar[str] = "diamond"
    title: ClassVar[str] = "Diamond"
    tip: ClassVar[str] = "Click the centre cell, then move out and click."

    cx: float
    cy: float
    reach: float

    def __post_init__(self) -> None:
        super().__post_init__()
        if not all(math.isfinite(v) for v in (self.cx, self.cy)):
            raise ValueError("Diamond centre must be finite.")
        if not math.isfinite(self.reach) or not 0 < self.reach <= 50:
            raise ValueError("Diamond reach must be above 0 and at most 50.")

    @classmethod
    def snap_anchor(cls, point: QPointF) -> QPointF:
        return snap_cell_center(point)

    @classmethod
    def from_anchor(
        cls,
        anchor: QPointF,
        pointer: QPointF,
        *,
        constrain: bool = False,
        style: ShapeStyle | None = None,
    ) -> Self:
        center = snap_cell_center(anchor)
        reach = abs(pointer.x() - center.x()) + abs(pointer.y() - center.y())
        return cls(
            center.x(),
            center.y(),
            min(50.0, max(1.0, float(round(reach)))),
            style=style if style is not None else ShapeStyle(),
        )

    @classmethod
    def sample(cls) -> Self:
        return cls(0.5, 0.5, 0.45)

    @property
    def center(self) -> QPointF:
        return QPointF(self.cx, self.cy)

    def outline_bounds(self) -> QRectF:
        return QRectF(self.cx - self.reach, self.cy - self.reach, 2 * self.reach, 2 * self.reach)

    def translated(self, dx: float, dy: float) -> Self:
        return replace(self, cx=self.cx + dx, cy=self.cy + dy)

    def signed_distance(self, x: float, y: float) -> float:
        # A diamond is a square turned by 45 degrees: use the exact box distance in that frame.
        root = math.sqrt(2)
        a, b = abs(x - self.cx), abs(y - self.cy)
        u = (a + b) / root - self.reach / root
        v = abs(a - b) / root - self.reach / root
        return math.hypot(max(u, 0), max(v, 0)) + min(max(u, v), 0)

    def path(self) -> QPainterPath:
        path = QPainterPath()
        path.addPolygon(
            QPolygonF(
                [
                    QPointF(self.cx, self.cy - self.reach),
                    QPointF(self.cx + self.reach, self.cy),
                    QPointF(self.cx, self.cy + self.reach),
                    QPointF(self.cx - self.reach, self.cy),
                ]
            )
        )
        path.closeSubpath()
        return path

    def label(self) -> str:
        return f"reach {self.reach:g}"


def prepare(session: MapSession, size: Size = MAP_SIZE, *, shared: bool = True) -> None:
    """Prepare a 400 x 300 map shown at 1:1 with 40 px cells and no grid lines."""
    pixmap = QPixmap(round(size.width), round(size.height))
    pixmap.fill(Qt.GlobalColor.black)
    session.prepare("map.png", pixmap, "folder", geometry=CELL_GEOMETRY, viewport=size)
    session.set_grid(False)
    if shared:
        assert session.publish()


def add_shape(session: MapSession, name: str, shape: GenericShape, order: int = 0) -> None:
    session.add_overlay(Overlay(name, shape, Space.GRID, Audience.PLAYERS, order))


class Emissions:
    """Counts how often a signal fired."""

    def __init__(self, signal: SignalInstance) -> None:
        self.count = 0
        signal.connect(self._record)

    def _record(self, *_: object) -> None:
        self.count += 1


def click(
    session: MapSession,
    x: float,
    y: float,
    *,
    tolerance: float = 0.1,
    constrain: bool = False,
) -> None:
    """A left click on the preview, given in grid units."""
    point = QPointF(x, y)
    session.shapes.press(point, tolerance=tolerance, constrain=constrain)
    session.shapes.release(point)


def place(
    session: MapSession,
    tool: str,
    first: tuple[float, float],
    second: tuple[float, float],
    *,
    constrain: bool = False,
) -> str:
    """Place a shape with two clicks and return its identity."""
    session.set_tool(tool)
    click(session, *first)
    click(session, *second, constrain=constrain)
    identity = session.shapes.selected_id
    assert identity is not None
    return identity


def render(
    session: MapSession,
    audience: Audience = Audience.PLAYERS,
    size: Size = MAP_SIZE,
    ratio: float = 1,
) -> QImage:
    image = QImage(
        round(size.width * ratio),
        round(size.height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    painter = QPainter(image)
    try:
        paint_scene(painter, session, size, "#ffffffff", audience, ratio)
    finally:
        painter.end()
    return image
