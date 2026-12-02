"""Typed extension boundary, independent of widgets and authoring tools."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QTransform

from .model import DisplayGeometry, MapView, Size, image_origin, overview_view, rotate_vector


def transform_scale(transform: QTransform) -> float:
    """Length of a transformed unit vector, including quarter-turn transforms."""
    return math.hypot(transform.m11(), transform.m12())


class Space(Enum):
    MAP = "map"
    GRID = "grid"
    VIEWPORT = "viewport"


class Audience(Enum):
    PLAYERS = "players"
    DM = "dm"


@dataclass(frozen=True, slots=True)
class RenderContext:
    image: Size
    viewport: Size
    player_viewport: Size
    view: MapView
    geometry: DisplayGeometry
    audience: Audience
    device_ratio: float = 1.0
    dm_preview_upright: bool = True

    def transform(self, space: Space) -> QTransform:
        if space is Space.VIEWPORT:
            return QTransform()
        projected = (
            self.view
            if self.audience is Audience.PLAYERS
            else overview_view(self.view, self.image, self.viewport, self.dm_preview_upright)
        )
        ox, oy = image_origin(projected, self.viewport)
        a, b = rotate_vector(projected.zoom, 0, projected.quarter_turns)
        c, d = rotate_vector(0, projected.zoom, projected.quarter_turns)
        transform = QTransform(a, b, c, d, ox, oy)
        if space is Space.GRID:
            cell = self.view.cell_px / self.view.zoom
            transform.translate(self.view.grid_offset_x * cell, self.view.grid_offset_y * cell)
            transform.scale(cell, cell)
        return transform

    def inverse(self, space: Space) -> QTransform:
        transform, ok = self.transform(space).inverted()
        if not ok:
            raise ValueError("Overlay coordinate transform is not invertible.")
        return transform

    def to_target(self, space: Space, point: QPointF) -> QPointF:
        return self.transform(space).map(point)

    def from_target(self, space: Space, point: QPointF) -> QPointF:
        return self.inverse(space).map(point)

    def image_rect(self) -> QRectF:
        return self.transform(Space.MAP).mapRect(QRectF(0, 0, self.image.width, self.image.height))


class Drawable(Protocol):
    def bounds(self) -> QRectF:
        """Conservative local bounds, including strokes and text extents."""
        ...

    def draw(self, painter: QPainter, context: RenderContext) -> None: ...


@dataclass(frozen=True, slots=True)
class Overlay:
    identity: str
    drawable: Drawable
    space: Space = Space.MAP
    audience: Audience = Audience.PLAYERS
    order: int = 0
    visible: bool = True

    def __post_init__(self) -> None:
        if not self.identity or self.identity != self.identity.strip():
            raise ValueError("Overlay identity must be nonempty, without surrounding spaces.")
        if not isinstance(self.space, Space) or not isinstance(self.audience, Audience):
            raise ValueError("Invalid overlay space or audience.")
        if type(self.order) is not int or type(self.visible) is not bool:
            raise ValueError("Overlay order must be an integer and visibility a boolean.")


class OverlayRenderError(RuntimeError):
    pass


def render_overlays(
    painter: QPainter, entries: tuple[Overlay, ...], context: RenderContext
) -> None:
    eligible = tuple(
        item
        for item in entries
        if item.visible and (context.audience is Audience.DM or item.audience is Audience.PLAYERS)
    )
    if not eligible:
        return
    # Composite through a separate layer: callbacks cannot disable the final image-area clip.
    ratio = context.device_ratio
    layer = QImage(
        math.ceil(context.viewport.width * ratio),
        math.ceil(context.viewport.height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    if layer.isNull():
        raise OverlayRenderError("Overlay layer allocation failed.")
    layer.setDevicePixelRatio(ratio)
    layer.fill(Qt.GlobalColor.transparent)
    target = QPainter(layer)
    if not target.isActive():
        raise OverlayRenderError("Overlay layer painter could not start.")
    transforms: dict[Space, QTransform] = {}
    image_area: QRectF | None = None
    visible_area = QRectF()
    try:
        for item in sorted(eligible, key=lambda entry: entry.order):
            target.save()
            try:
                bounds = item.drawable.bounds()
                if not all(
                    math.isfinite(v)
                    for v in (bounds.x(), bounds.y(), bounds.width(), bounds.height())
                ):
                    raise ValueError("Bounds must be finite.")
                if bounds.width() < 0 or bounds.height() < 0:
                    raise ValueError("Bounds must not have negative extents.")
                if image_area is None:
                    image_area = context.image_rect()
                    visible_area = image_area.intersected(
                        QRectF(0, 0, context.viewport.width, context.viewport.height)
                    )
                transform = transforms.get(item.space)
                if transform is None:
                    transform = context.transform(item.space)
                    transforms[item.space] = transform
                if not transform.mapRect(bounds).intersects(visible_area):
                    continue
                target.setTransform(transform)
                target.setRenderHint(QPainter.RenderHint.Antialiasing)
                item.drawable.draw(target, context)
            except Exception as exc:
                raise OverlayRenderError(f"Overlay '{item.identity}' failed: {exc}") from exc
            finally:
                target.restore()
    finally:
        target.end()
    painter.save()
    try:
        assert image_area is not None
        painter.setClipRect(image_area, Qt.ClipOperation.IntersectClip)
        painter.drawImage(QPointF(0, 0), layer)
    finally:
        painter.restore()
