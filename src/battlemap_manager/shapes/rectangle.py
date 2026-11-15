"""Rectangle, shown as "Square" on the tool bar: two corners snapped to grid intersections."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import ClassVar, Self

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath

from .base import GenericShape, ShapeStyle, register_shape
from .grid import snap_intersection

MAX_SPAN = 200.0


@register_shape
@dataclass(frozen=True)
class RectangleShape(GenericShape):
    kind: ClassVar[str] = "rectangle"
    title: ClassVar[str] = "Square"
    tip: ClassVar[str] = (
        "Click one corner, then the opposite corner. Hold Shift for an exact square."
    )

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        super().__post_init__()
        if not all(math.isfinite(v) for v in (self.x, self.y)):
            raise ValueError("Rectangle position must be finite.")
        if not all(math.isfinite(v) and 0 < v <= MAX_SPAN for v in (self.w, self.h)):
            raise ValueError(f"Rectangle sides must be above 0 and at most {MAX_SPAN:g} cells.")

    @classmethod
    def snap_anchor(cls, point: QPointF) -> QPointF:
        return snap_intersection(point)

    @classmethod
    def from_anchor(
        cls,
        anchor: QPointF,
        pointer: QPointF,
        *,
        constrain: bool = False,
        style: ShapeStyle | None = None,
    ) -> Self:
        first, second = snap_intersection(anchor), snap_intersection(pointer)
        dx, dy = second.x() - first.x(), second.y() - first.y()
        if constrain:
            side = max(abs(dx), abs(dy))
            dx, dy = side if dx >= 0 else -side, side if dy >= 0 else -side
        # A corner on the anchor still leaves a one-cell side, growing right and down.
        dx = min(MAX_SPAN, max(-MAX_SPAN, dx or 1.0))
        dy = min(MAX_SPAN, max(-MAX_SPAN, dy or 1.0))
        return cls(
            min(first.x(), first.x() + dx),
            min(first.y(), first.y() + dy),
            abs(dx),
            abs(dy),
            style=style if style is not None else ShapeStyle(),
        )

    @classmethod
    def sample(cls) -> Self:
        return cls(0.1, 0.1, 0.8, 0.8)

    @property
    def center(self) -> QPointF:
        return QPointF(self.x + self.w / 2, self.y + self.h / 2)

    def outline_bounds(self) -> QRectF:
        return QRectF(self.x, self.y, self.w, self.h)

    def translated(self, dx: float, dy: float) -> Self:
        return replace(self, x=self.x + dx, y=self.y + dy)

    def signed_distance(self, x: float, y: float) -> float:
        # Exact box distance: Euclidean outside (also past the corners), deepest edge inside.
        qx = abs(x - (self.x + self.w / 2)) - self.w / 2
        qy = abs(y - (self.y + self.h / 2)) - self.h / 2
        return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0)

    def path(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.outline_bounds())
        return path

    def label(self) -> str:
        return f"{self.w:g} \u00d7 {self.h:g}"

    def describe(self) -> str:
        return f"{'Square' if self.w == self.h else 'Rectangle'} {self.label()}"
