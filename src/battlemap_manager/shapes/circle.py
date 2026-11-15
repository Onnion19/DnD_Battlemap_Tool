"""Circle: the center sits on a cell center and the radius moves in half-cell steps."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import ClassVar, Self

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter, QPainterPath

from .base import GenericShape, ShapeStyle, register_shape
from .grid import snap_cell_center

MIN_RADIUS = 0.5
MAX_RADIUS = 100.0


@register_shape
@dataclass(frozen=True)
class CircleShape(GenericShape):
    kind: ClassVar[str] = "circle"
    title: ClassVar[str] = "Circle"
    tip: ClassVar[str] = "Click a cell for the center, then move out and click to set the radius."

    cx: float
    cy: float
    radius: float

    def __post_init__(self) -> None:
        super().__post_init__()
        if not all(math.isfinite(v) for v in (self.cx, self.cy)):
            raise ValueError("Circle center must be finite.")
        if not math.isfinite(self.radius) or not 0 < self.radius <= MAX_RADIUS:
            raise ValueError(f"Circle radius must be above 0 and at most {MAX_RADIUS:g} cells.")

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
        distance = math.hypot(pointer.x() - center.x(), pointer.y() - center.y())
        # Half-cell steps keep the diameter a whole number of cells; 0.5 fits inside one cell.
        radius = min(MAX_RADIUS, max(MIN_RADIUS, math.floor(distance * 2 + 0.5) / 2))
        return cls(
            center.x(), center.y(), radius, style=style if style is not None else ShapeStyle()
        )

    @classmethod
    def sample(cls) -> Self:
        return cls(0.5, 0.5, 0.42)

    @classmethod
    def paint_anchor(cls, painter: QPainter, anchor: QPointF, px: float) -> None:
        center = snap_cell_center(anchor)
        painter.drawRect(QRectF(center.x() - 0.5, center.y() - 0.5, 1, 1))
        super().paint_anchor(painter, center, px)

    @property
    def center(self) -> QPointF:
        return QPointF(self.cx, self.cy)

    def outline_bounds(self) -> QRectF:
        return QRectF(
            self.cx - self.radius, self.cy - self.radius, self.radius * 2, self.radius * 2
        )

    def translated(self, dx: float, dy: float) -> Self:
        return replace(self, cx=self.cx + dx, cy=self.cy + dy)

    def signed_distance(self, x: float, y: float) -> float:
        return math.hypot(x - self.cx, y - self.cy) - self.radius

    def path(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(self.center, self.radius, self.radius)
        return path

    def label(self) -> str:
        return f"\u00d8 {self.radius * 2:g} (R {self.radius:g})"
