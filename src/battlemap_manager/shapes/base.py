"""Abstract shape base class, shared style and the registry of shape kinds.

A shape is an immutable value in grid space (one unit is one cell). The same instance is the
overlay drawable, so the player screen and the DM preview render it identically and a shape
stays a constant physical size. Everything kind-specific lives in a ``GenericShape`` subclass;
the editor, the preview, the tool bar and the panel only use this base class and the
``SHAPE_TYPES`` registry. To add a kind, subclass ``GenericShape`` in its own module, implement
the abstract members, decorate the class with ``@register_shape`` and import the module in
``shapes/__init__.py``.
"""

from __future__ import annotations

import inspect
import math
import re
from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import ClassVar, Self

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform

from ..model import MIN_CELL_PX
from ..overlays import Audience, RenderContext, transform_scale
from ..tools import EDIT, RESERVED_TOOLS, SELECT

MAX_BORDER_PX = 20.0
# The DM preview is a miniature of the player screen, so thin borders stay visible there.
MIN_DM_BORDER_PX = 1.5
MAX_RASTER_BYTES = 256 * 1024
MAX_RASTERS = 4
type RasterKey = tuple[float, float, float, float, float, float, float, float, int, int, int]
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_KIND = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True, slots=True)
class ShapeStyle:
    """Look of a shape: border width in player logical pixels and colors as ``#rrggbb``."""

    border_px: float = 3.0
    border_color: str = "#ff3b30"
    fill_color: str = "#ff3b30"
    fill_opacity: int = 35

    def __post_init__(self) -> None:
        if (
            isinstance(self.border_px, bool)
            or not isinstance(self.border_px, int | float)
            or not 0 <= self.border_px <= MAX_BORDER_PX
        ):
            raise ValueError(f"Border width must be from 0 to {MAX_BORDER_PX:g} pixels.")
        for color in (self.border_color, self.fill_color):
            if not isinstance(color, str) or not _COLOR.fullmatch(color):
                raise ValueError("Shape colors must be written as #rrggbb.")
        if type(self.fill_opacity) is not int or not 0 <= self.fill_opacity <= 100:
            raise ValueError("Fill opacity must be an integer from 0 to 100.")


@dataclass(frozen=True)
class GenericShape(ABC):
    """Immutable grid-space shape that is also the overlay ``Drawable`` that renders it.

    Subclasses are frozen dataclasses that declare their geometry as positional fields (the
    inherited ``style`` is keyword-only) and keep it valid and finite in ``__post_init__``,
    because a drawable that raises blacks out the player screen. Avoid ``slots=True``.
    """

    kind: ClassVar[str]  # Tool key and registry key: a lowercase identifier, unique.
    title: ClassVar[str]  # Name on the tool bar button.
    tip: ClassVar[str]  # One sentence on how to place the shape.

    style: ShapeStyle = field(default_factory=ShapeStyle, kw_only=True)
    # Geometry/style remain immutable; replacement shapes start with an empty, bounded cache.
    _rasters: OrderedDict[RasterKey, QImage] = field(
        default_factory=OrderedDict, init=False, compare=False, repr=False
    )

    def __post_init__(self) -> None:
        if not isinstance(self.style, ShapeStyle):
            raise TypeError("Shape style must be a ShapeStyle.")

    @classmethod
    @abstractmethod
    def snap_anchor(cls, point: QPointF) -> QPointF:
        """Snap the first click to the place this kind anchors on (grid units)."""

    @classmethod
    @abstractmethod
    def from_anchor(
        cls,
        anchor: QPointF,
        pointer: QPointF,
        *,
        constrain: bool = False,
        style: ShapeStyle | None = None,
    ) -> Self:
        """Build the snapped shape spanned by the anchor and the pointer (grid units).

        Total for every finite input: it never raises, clamps to the kind's size limits, and
        returns the kind's smallest shape when the pointer is on the anchor. It drives the live
        ghost, the edit flow and press-drag-release. ``constrain`` is the Shift key and asks for
        equal proportions where that means something.
        """

    @classmethod
    @abstractmethod
    def sample(cls) -> Self:
        """A representative shape inside the unit square; the tool icon is painted from it."""

    @classmethod
    def paint_anchor(cls, painter: QPainter, anchor: QPointF, px: float) -> None:
        """Mark a placed anchor with the painter's pen. ``px`` is one screen pixel in cells."""
        painter.drawEllipse(anchor, 4 * px, 4 * px)

    @property
    @abstractmethod
    def center(self) -> QPointF: ...

    @abstractmethod
    def outline_bounds(self) -> QRectF:
        """Bounds of the geometry alone, without the stroke."""

    @abstractmethod
    def translated(self, dx: float, dy: float) -> Self: ...

    @abstractmethod
    def signed_distance(self, x: float, y: float) -> float:
        """Distance in cells to the outline: negative inside, positive outside."""

    @abstractmethod
    def path(self) -> QPainterPath:
        """The geometry in cells as one closed outline; the base class fills and strokes it."""

    @abstractmethod
    def label(self) -> str:
        """Short size readout such as ``3 x 5``."""

    def paint(self, painter: QPainter) -> None:
        """Draw the geometry with the painter's current pen, brush and transform."""
        painter.drawPath(self.path())

    def bounds(self) -> QRectF:
        # Widest stroke possible, in cells, at the smallest allowed cell size.
        margin = self.style.border_px / MIN_CELL_PX + 0.5
        return self.outline_bounds().adjusted(-margin, -margin, margin, margin)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        style = self.style
        transform = painter.transform()
        scale = transform_scale(transform)
        painter.save()
        try:
            # Qt rasterizes a curve several times slower while the painter carries the scale of a
            # whole cell (dozens of pixels), so the outline is mapped to pixels and drawn plain.
            painter.resetTransform()
            if style.fill_opacity > 0:
                fill = QColor(style.fill_color)
                fill.setAlphaF(style.fill_opacity / 100)
                painter.setBrush(fill)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            if style.border_px > 0:
                width = style.border_px * scale / context.view.cell_px
                if context.audience is Audience.DM:
                    width = max(width, MIN_DM_BORDER_PX)
                pen = QPen(QColor(style.border_color), width)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                painter.setPen(pen)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
            self._paint_raster(painter, transform)
        finally:
            painter.restore()

    def _paint_raster(self, painter: QPainter, transform: QTransform) -> None:
        scale = transform_scale(transform)
        a, b, c, d = transform.m11(), transform.m12(), transform.m21(), transform.m22()
        ratio = painter.deviceTransform().m11()
        width = painter.pen().widthF() if self.style.border_px else 0.0
        bounds = transform.mapRect(self.outline_bounds())
        margin = width * painter.pen().miterLimit() + 1 / ratio
        bounds.adjust(-margin, -margin, margin, margin)
        left = math.floor(round(bounds.left() * ratio, 9))
        top = math.floor(round(bounds.top() * ratio, 9))
        w = math.ceil(round(bounds.right() * ratio, 9)) - left
        h = math.ceil(round(bounds.bottom() * ratio, 9)) - top
        if (
            w * h * 4 > MAX_RASTER_BYTES
            or painter.opacity() != 1
            or painter.compositionMode() != QPainter.CompositionMode.CompositionMode_SourceOver
            or not transform.isAffine()
            or a != d
            or b != -c
            or (a != 0 and b != 0)
            or scale <= 0
        ):
            painter.drawPath(transform.map(self.path()))
            return
        origin = QPointF(left / ratio, top / ratio)
        dx, dy = transform.dx() - origin.x(), transform.dy() - origin.y()
        # Ignore sub-nanopixel roundoff from integer-pixel pans, but preserve subpixel coverage.
        key = (
            a,
            b,
            c,
            d,
            width,
            ratio,
            round(dx, 9),
            round(dy, 9),
            painter.renderHints().value,
            w,
            h,
        )
        raster = self._rasters.get(key)
        if raster is None:
            raster = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            if raster.isNull():
                raise RuntimeError("Shape raster allocation failed.")
            raster.setDevicePixelRatio(ratio)
            raster.fill(Qt.GlobalColor.transparent)
            target = QPainter(raster)
            if not target.isActive():
                raise RuntimeError("Shape raster painter could not start.")
            try:
                target.setRenderHints(painter.renderHints())
                target.setPen(painter.pen())
                target.setBrush(painter.brush())
                local = QTransform(a, b, c, d, dx, dy)
                target.drawPath(local.map(self.path()))
            finally:
                target.end()
            self._rasters[key] = raster
            if len(self._rasters) > MAX_RASTERS:
                self._rasters.popitem(last=False)
        else:
            self._rasters.move_to_end(key)
        painter.drawImage(origin, raster)

    def hit(self, x: float, y: float, *, tolerance: float, cell_px: float) -> bool:
        """Whether a grid-space point selects this shape; ``tolerance`` is in cells.

        Only a shape with a visible fill is hit inside, so a hollow ring does not block clicks
        on whatever lies within it.
        """
        distance = self.signed_distance(x, y)
        reach = self.style.border_px / (2 * cell_px) + tolerance
        if self.style.fill_opacity > 0:
            return distance <= reach
        return abs(distance) <= reach

    def with_style(self, style: ShapeStyle) -> Self:
        return replace(self, style=style)

    def describe(self) -> str:
        return f"{self.title} {self.label()}"


SHAPE_TYPES: dict[str, type[GenericShape]] = {}


def register_shape[S: GenericShape](cls: type[S]) -> type[S]:
    """Class decorator that makes a concrete shape kind available to every tool."""
    name = cls.__name__
    kind = getattr(cls, "kind", None)
    if not isinstance(kind, str) or not _KIND.fullmatch(kind):
        raise ValueError(f"{name}.kind must be a lowercase identifier.")
    if kind in RESERVED_TOOLS:
        raise ValueError(f"Shape kind '{kind}' is reserved for a built-in tool.")
    if kind in SHAPE_TYPES:
        raise ValueError(f"Shape kind '{kind}' is already registered.")
    for attribute in ("title", "tip"):
        value = getattr(cls, attribute, None)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name}.{attribute} must be a nonempty string.")
    if inspect.isabstract(cls):
        raise TypeError(f"{name} does not implement every abstract shape member.")
    # Checked on the class itself: a subclass that skips @dataclass would inherit the base's flag.
    params = cls.__dict__.get("__dataclass_params__")
    if not getattr(params, "frozen", False):
        raise TypeError(f"{name} must be declared with @dataclass(frozen=True).")
    SHAPE_TYPES[kind] = cls
    return cls


def is_shape_tool(tool: str) -> bool:
    """True for the select and edit tools and for every registered creation tool."""
    return tool in (SELECT, EDIT) or tool in SHAPE_TYPES
