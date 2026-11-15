"""Grid-space helpers: one unit is one cell, cell centers sit at i + 0.5, lines at integers."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF

from ..model import MapView, Size


def snap_cell_center(point: QPointF) -> QPointF:
    return QPointF(math.floor(point.x()) + 0.5, math.floor(point.y()) + 0.5)


def snap_intersection(point: QPointF) -> QPointF:
    # floor(v + 0.5) rounds halves up, unlike round(), which rounds them to even.
    return QPointF(math.floor(point.x() + 0.5), math.floor(point.y() + 0.5))


def image_cells_rect(view: MapView, image: Size) -> QRectF:
    """The map image in grid units; the grid origin is the first grid line plus the offset."""
    cells_per_pixel = view.zoom / view.cell_px
    return QRectF(
        -view.grid_offset_x,
        -view.grid_offset_y,
        image.width * cells_per_pixel,
        image.height * cells_per_pixel,
    )


def clamp_cell_delta(center: QPointF, dx: int, dy: int, bounds: QRectF) -> tuple[int, int]:
    """Limit a whole-cell move so the center stays inside ``bounds``.

    A center that is already outside may stay where it is, but may not move further out.
    """

    def clamp(delta: int, position: float, low: float, high: float) -> int:
        first = min(math.ceil(low - position - 1e-9), 0)
        last = max(math.floor(high - position + 1e-9), 0)
        return min(last, max(first, delta))

    return (
        clamp(dx, center.x(), bounds.left(), bounds.right()),
        clamp(dy, center.y(), bounds.top(), bounds.bottom()),
    )
