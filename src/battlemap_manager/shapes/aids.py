"""What only the DM sees while working with shapes: snap grid, anchor marker, ghost and readout.

Painted over the preview by ``MapPreview`` after the scene, so pointer movement repaints the
private preview and never the player screen.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from ..model import Size
from ..overlays import RenderContext, Space, transform_scale
from .base import GenericShape
from .grid import image_cells_rect

if TYPE_CHECKING:
    from ..session import MapSession

# Distinct from the yellow frame that marks the player viewport on the preview.
ACCENT = QColor("#00d1ff")
# Below this cell size the snap grid would only be a haze.
SNAP_GRID_MIN_PX = 6.0
READOUT_OFFSET = 14.0
READOUT_PADDING = 4.0


def paint_aids(
    painter: QPainter, session: MapSession, context: RenderContext, pointer: QPointF | None
) -> None:
    editor = session.shapes
    kind, selected, ghost = editor.kind, editor.selected, editor.ghost
    if not session.shared or (kind is None and selected is None):
        return
    transform = context.transform(Space.GRID)
    px = 1 / transform_scale(transform)  # One screen pixel, in cells.
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(context.image_rect())
        painter.setTransform(transform)
        if kind is not None:
            _snap_grid(painter, context, px)
        if selected is not None:
            _outline(painter, selected, px, dashed=False)
        if ghost is not None:
            ghost.draw(painter, context)
            _outline(painter, ghost, px, dashed=True)
        marker = editor.anchor if editor.anchor is not None else editor.hover
        if kind is not None and marker is not None:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ACCENT, 2 * px))
            kind.paint_anchor(painter, marker, px)
    finally:
        painter.restore()
    if ghost is not None and pointer is not None:
        _readout(painter, ghost.label(), pointer, context.viewport)


def _snap_grid(painter: QPainter, context: RenderContext, px: float) -> None:
    if 1 / px < SNAP_GRID_MIN_PX:
        return
    area = image_cells_rect(context.view, context.image)
    path = QPainterPath()
    for x in range(math.ceil(area.left()), math.floor(area.right()) + 1):
        path.moveTo(x, area.top())
        path.lineTo(x, area.bottom())
    for y in range(math.ceil(area.top()), math.floor(area.bottom()) + 1):
        path.moveTo(area.left(), y)
        path.lineTo(area.right(), y)
    # A dark underlay and a light line keep the grid readable on both dark and light maps.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(0, 0, 0, 70), 3 * px))
    painter.drawPath(path)
    painter.setPen(QPen(QColor(255, 255, 255, 110), px))
    painter.drawPath(path)


def _outline(painter: QPainter, shape: GenericShape, px: float, *, dashed: bool) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(0, 0, 0, 170), 5 * px))
    shape.paint(painter)
    pen = QPen(ACCENT, 2.5 * px, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
    painter.setPen(pen)
    shape.paint(painter)


def _readout(painter: QPainter, text: str, pointer: QPointF, viewport: Size) -> None:
    painter.save()
    try:
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 2 * READOUT_PADDING
        height = metrics.height() + 2 * READOUT_PADDING
        x = min(max(pointer.x() + READOUT_OFFSET, 0), max(viewport.width - width, 0))
        y = min(max(pointer.y() + READOUT_OFFSET, 0), max(viewport.height - height, 0))
        box = QRectF(x, y, width, height)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 200))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    finally:
        painter.restore()
