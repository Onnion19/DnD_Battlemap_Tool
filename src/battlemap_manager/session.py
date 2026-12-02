"""Prepared scene, local view operations and fail-closed publication state."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter, QPen, QPixmap

from . import model as bm
from .fog import paint_opacity
from .model import DisplayGeometry, MapView, Size
from .overlays import Overlay
from .settings import Settings
from .shapes import ShapeEditor, is_shape_tool
from .tools import EDIT, FOG_TOOLS, PAN, REVEAL


def read_image(path: Path) -> QPixmap:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise OSError(f"Image could not be read: {reader.errorString()}")
    pixmap = QPixmap.fromImage(image)
    if pixmap.isNull():
        raise MemoryError("Not enough memory for the map image.")
    # Asset pixel coordinates must not acquire a DPR from filenames such as @2x.
    pixmap.setDevicePixelRatio(1.0)
    return pixmap


def new_fog_mask(width: int, height: int) -> QImage:
    mask = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    if mask.isNull():
        raise MemoryError("Not enough memory for the fog mask.")
    mask.fill(Qt.GlobalColor.black)
    return mask


class MapSession(QObject):
    changed = Signal()
    error = Signal(str)
    projection_changed = Signal()

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.dm_preview_upright = settings.dm_preview_upright()
        self.folder_key = ""
        self.path: str | None = None
        self.pixmap: QPixmap | None = None
        self.image = Size(0, 0)
        self.viewport = Size(960, 540)
        self.geometry = DisplayGeometry(1920)
        self.view: MapView | None = None
        self.shared = False
        self.presentation_blocked = False
        self.fog_enabled = False
        self.fog_mask: QImage | None = None
        self._tool = PAN
        self.shapes = ShapeEditor(self)
        self._brush_outer_radius = 40.0
        self._brush_inner_radius = 40.0
        self.reveal_opacity = 0
        self.hide_opacity = 100
        self.reveal_outer_opacity = 0
        self.hide_outer_opacity = 100
        # Monotonic count of applied fog strokes (used to detect painting, e.g. tutorial).
        self.fog_strokes = 0
        self.dm_opacity = 50
        self._overlays: tuple[Overlay, ...] = ()
        self._pristine = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.save)

    def save(self) -> None:
        self._timer.stop()
        if (
            self.folder_key
            and self.path is not None
            and self.view is not None
            and not self._pristine
        ):
            self.settings.save_view(self.folder_key, self.path, self.view, self.geometry)

    @property
    def overlays(self) -> tuple[Overlay, ...]:
        return self._overlays

    @property
    def tool(self) -> str:
        return self._tool

    def tool_available(self, tool: str) -> bool:
        """Whether a left-button tool can be used now: fog needs fog, shapes need a live map."""
        if tool == PAN:
            return True
        if tool in FOG_TOOLS:
            return self.fog_enabled
        if not is_shape_tool(tool):
            return False
        return self.shared and (tool != EDIT or self.shapes.selected is not None)

    def set_tool(self, tool: str) -> None:
        """Switch tool; one that cannot be used right now leaves the pan tool active."""
        previous = self._tool
        self._switch_tool(tool if self.tool_available(tool) else PAN)
        if self._tool != previous:
            self.changed.emit()

    def _switch_tool(self, tool: str) -> None:
        self._tool = tool
        self.shapes.tool_changed(tool)

    def _leave_shape_tool(self) -> None:
        if is_shape_tool(self._tool):
            self._switch_tool(PAN)

    def prepare(
        self,
        path: str,
        pixmap: QPixmap,
        folder_key: str,
        *,
        geometry: DisplayGeometry | None = None,
        viewport: Size | None = None,
    ) -> None:
        self.save()
        self._reset()
        if geometry is not None:
            self.geometry = geometry
        if viewport is not None:
            self.viewport = viewport
        self.folder_key, self.path, self.pixmap = folder_key, path, pixmap
        self.image = Size(pixmap.width(), pixmap.height())
        stored = self.settings.view(folder_key, path, self.geometry)
        self._pristine = stored is None
        if stored is not None and bm.clamp_cell(stored.cell_px) != stored.cell_px:
            self.error.emit("Saved physical cell size exceeds the 8..400 logical-pixel bounds.")
        if stored is None and bm.default_cell_px(self.geometry) != (
            bm.CM_PER_INCH * self.geometry.px_per_cm
        ):
            self.error.emit("Default calibrated spacing was bounded to 8..400 logical pixels.")
        self.view = (
            bm.clamp_view(stored, self.image, self.viewport)
            if stored
            else bm.initial_view(self.image, self.viewport, bm.default_cell_px(self.geometry))
        )
        self.changed.emit()

    def _reset(self) -> None:
        self.shared = False
        self.presentation_blocked = False
        self.fog_enabled = False
        self.fog_mask = None
        self._tool = PAN
        self.dm_opacity = 50
        self._overlays = ()
        self.shapes.reset()

    def clear(self) -> None:
        self.save()
        self._reset()
        self.path, self.pixmap, self.view = None, None, None
        self.image = Size(0, 0)
        self.changed.emit()

    def blackout(self) -> None:
        self.shared = False
        self._leave_shape_tool()
        self.changed.emit()

    def fail(self, message: str) -> None:
        self.shared = False
        self.presentation_blocked = True
        self._leave_shape_tool()
        self.changed.emit()
        self.error.emit(message)

    def publish(self) -> bool:
        if self.pixmap is None:
            self.error.emit("Prepare a map before showing it.")
            return False
        if self.presentation_blocked:
            self.error.emit("Player display is blocked. Prepare again or allocate fresh fog.")
            return False
        self.shared = True
        self.changed.emit()
        return True

    def set_viewport(self, size: Size) -> None:
        if min(size.width, size.height) <= 0 or size == self.viewport:
            return
        self.viewport = size
        if self.view is not None:
            self.view = (
                bm.fit(self.view, self.image, size)
                if self._pristine
                else bm.clamp_view(self.view, self.image, size)
            )
        self.changed.emit()

    def calibrate(self, geometry: DisplayGeometry, *, reset: bool = False) -> None:
        old = self.geometry
        self.geometry = geometry
        raw = bm.CM_PER_INCH * geometry.px_per_cm
        if self.view is not None:
            cm = bm.CM_PER_INCH if reset or self._pristine else self.view.cell_px / old.px_per_cm
            raw = cm * geometry.px_per_cm
            self.view = replace(self.view, cell_px=bm.clamp_cell(raw))
            if not self._pristine:
                self._timer.start()
        if bm.clamp_cell(raw) != raw:
            self.error.emit(
                "Calibrated spacing exceeds 8..400 logical pixels; spacing was bounded. "
                "Check the displayed cm value."
            )
        self.changed.emit()

    def _apply(self, view: MapView) -> None:
        self.view = view
        self._pristine = False
        self._timer.start()
        self.changed.emit()

    def zoom(self, steps: int) -> None:
        if self.view is not None:
            self._apply(bm.step_zoom(self.view, steps, self.image, self.viewport))

    def zoom_at(self, factor: float, x: float, y: float) -> None:
        if self.view is not None:
            self._apply(bm.zoom_at(self.view, factor, (x, y), self.image, self.viewport))

    def pan(self, dx: float, dy: float) -> None:
        if self.view is not None:
            self._apply(bm.pan(self.view, dx, dy, self.image, self.viewport))

    def center_on(self, x: float, y: float) -> None:
        if self.view is not None:
            self._apply(bm.center_on(self.view, x, y, self.image, self.viewport))

    def fit(self) -> None:
        if self.view is not None:
            self._apply(bm.fit(self.view, self.image, self.viewport))

    def _cancel_projection_gestures(self) -> None:
        if self.shapes.pending:
            self.shapes.cancel()
        self.shapes.leave()
        self.shapes.set_constrain(False)
        self.projection_changed.emit()

    def rotate(self, steps: int) -> None:
        if self.view is not None:
            view = bm.rotate(self.view, steps, self.image, self.viewport)
            if view != self.view:
                self._cancel_projection_gestures()
                self._apply(view)

    def set_dm_preview_upright(self, upright: bool) -> None:
        if upright == self.dm_preview_upright:
            return
        if self.settings.set("dm_preview_upright", "1" if upright else "0"):
            self._cancel_projection_gestures()
            self.dm_preview_upright = upright
            self.changed.emit()

    def cell(self, steps: int) -> None:
        if self.view is not None:
            self._apply(bm.step_cell(self.view, steps))

    def reset_cell(self) -> None:
        if self.view is not None:
            self._apply(replace(self.view, cell_px=bm.default_cell_px(self.geometry)))

    def set_grid(self, shown: bool) -> None:
        if self.view is not None and self.view.grid != shown:
            self._apply(bm.toggle_grid(self.view))

    def toggle_grid(self) -> None:
        if self.view is not None:
            self._apply(bm.toggle_grid(self.view))

    def set_grid_offset(self, x_px: float, y_px: float) -> None:
        if self.view is not None:
            view = bm.set_grid_offset(self.view, x_px, y_px)
            if view != self.view:
                self._apply(view)

    def set_fog(self, enabled: bool) -> None:
        if self.pixmap is None or (
            self.fog_enabled == enabled and not (enabled and self.presentation_blocked)
        ):
            return
        try:
            mask = new_fog_mask(self.pixmap.width(), self.pixmap.height()) if enabled else None
        except MemoryError as exc:
            self.fail(f"Fog allocation failed. Player display is black. {exc}")
            return
        self.fog_mask = mask
        self.fog_enabled = enabled
        if enabled:
            self.presentation_blocked = False
            self._switch_tool(REVEAL)
        elif self._tool in FOG_TOOLS:
            self._switch_tool(PAN)
        self.changed.emit()

    def paint_fog(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        diameter: float,
        *,
        reveal: bool,
        hardness: int | None = None,
        target_opacity: int | None = None,
        inner_radius: float | None = None,
        outer_opacity: int | None = None,
    ) -> None:
        if (
            not math.isfinite(diameter)
            or diameter <= 0
            or not all(math.isfinite(v) for v in (*start, *end))
        ):
            raise ValueError("Fog coordinates and positive diameter must be finite.")
        if hardness is not None:
            self._validate_percent(hardness, "Brush hardness")
        inner = (
            diameter / 2 * (self.brush_hardness if hardness is None else hardness) / 100
            if inner_radius is None
            else inner_radius
        )
        if not math.isfinite(inner) or not 0 <= inner <= diameter / 2:
            raise ValueError("Inner radius must be finite and between zero and the outer radius.")
        target = (
            (self.reveal_opacity if reveal else self.hide_opacity)
            if target_opacity is None
            else target_opacity
        )
        self._validate_percent(target, "Target fog opacity")
        if outer_opacity is None:
            # An explicit inner target without an outer one keeps a single-target brush.
            outer_opacity = (
                (self.reveal_outer_opacity if reveal else self.hide_outer_opacity)
                if target_opacity is None
                else target
            )
        self._validate_percent(outer_opacity, "Outer target fog opacity")
        if not self.fog_enabled or self.fog_mask is None:
            return
        if inner != diameter / 2 or target != (0 if reveal else 100):
            paint_opacity(
                self.fog_mask,
                start,
                end,
                diameter,
                inner,
                target,
                reveal=reveal,
                outer_percent=outer_opacity,
            )
            self.fog_strokes += 1
            self.changed.emit()
            return
        painter = QPainter(self.fog_mask)
        if not painter.isActive():
            self.fail("Fog painter could not start. Player display is black.")
            return
        try:
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Clear
                if reveal
                else QPainter.CompositionMode.CompositionMode_Source
            )
            pen = QPen(Qt.GlobalColor.black)
            pen.setWidthF(diameter)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(*start), QPointF(*end))
            if start == end:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(Qt.GlobalColor.black)
                painter.drawEllipse(QPointF(*start), diameter / 2, diameter / 2)
        finally:
            painter.end()
        self.fog_strokes += 1
        self.changed.emit()

    @staticmethod
    def _validate_percent(value: int, name: str) -> None:
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError(f"{name} must be an integer from 0 to 100.")

    def set_brush_hardness(self, value: int) -> None:
        self._validate_percent(value, "Brush hardness")
        self._brush_inner_radius = self._brush_outer_radius * value / 100
        self.changed.emit()

    @property
    def brush_outer_radius(self) -> float:
        return self._brush_outer_radius

    @property
    def brush_inner_radius(self) -> float:
        return self._brush_inner_radius

    @property
    def brush_diameter(self) -> float:
        return self._brush_outer_radius * 2

    @brush_diameter.setter
    def brush_diameter(self, value: float) -> None:
        self.set_brush_radii(min(self._brush_inner_radius, value / 2), value / 2)

    @property
    def brush_hardness(self) -> float:
        return self._brush_inner_radius / self._brush_outer_radius * 100

    def set_brush_radii(self, inner: float, outer: float) -> None:
        if not all(math.isfinite(v) for v in (inner, outer)) or not (
            0.5 <= outer <= 500000 and 0 <= inner <= outer
        ):
            raise ValueError(
                "Brush radii must satisfy 0 <= inner <= outer, "
                "with outer between 0.5 and 500000 image pixels."
            )
        self._brush_inner_radius, self._brush_outer_radius = inner, outer
        self.changed.emit()

    def set_target_opacity(self, value: int, *, reveal: bool, outer: bool = False) -> None:
        self._validate_percent(value, "Target fog opacity")
        if outer:
            if reveal:
                self.reveal_outer_opacity = value
            else:
                self.hide_outer_opacity = value
        elif reveal:
            self.reveal_opacity = value
        else:
            self.hide_opacity = value
        self.changed.emit()

    def set_dm_opacity(self, value: int) -> None:
        if not 0 <= value <= 100:
            raise ValueError("DM fog opacity must be 0..100.")
        self.dm_opacity = value
        self.changed.emit()

    def add_overlay(self, entry: Overlay) -> None:
        if self.path is None:
            raise ValueError("Prepare a map before adding overlays.")
        if any(item.identity == entry.identity for item in self.overlays):
            raise ValueError(f"Duplicate overlay: {entry.identity}")
        self._overlays += (entry,)
        self.changed.emit()

    def update_overlay(self, entry: Overlay) -> None:
        if not any(item.identity == entry.identity for item in self.overlays):
            raise KeyError(entry.identity)
        self._overlays = tuple(
            entry if item.identity == entry.identity else item for item in self.overlays
        )
        self.changed.emit()

    def remove_overlay(self, identity: str) -> None:
        self.remove_overlays((identity,))

    def remove_overlays(self, identities: Iterable[str]) -> None:
        """Remove several overlays with one change notification; unknown identities raise."""
        wanted = set(identities)
        missing = wanted - {item.identity for item in self.overlays}
        if missing:
            raise KeyError(min(missing))
        if wanted:
            self._overlays = tuple(item for item in self.overlays if item.identity not in wanted)
            self.changed.emit()
