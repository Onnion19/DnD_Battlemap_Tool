"""Raster player canvas and fitted DM preview."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from . import model as bm
from .model import Size
from .overlays import Audience, OverlayRenderError, RenderContext, Space, transform_scale
from .overlays import render_overlays as draw_overlays
from .session import MapSession
from .shapes import is_shape_tool
from .shapes.aids import paint_aids
from .tools import FOG_TOOLS, SELECT

# How far from a shape's edge, in preview pixels, a click still selects it.
SELECT_SLOP_PX = 6.0


def context_for(
    session: MapSession,
    size: Size,
    audience: Audience,
    ratio: float = 1,
    view: bm.MapView | None = None,
) -> RenderContext:
    """``view`` replaces the session's player view, e.g. for an off-screen export."""
    view = session.view if view is None else view
    if view is None:
        raise ValueError("There is no prepared view.")
    return RenderContext(
        session.image,
        size,
        session.viewport if view is session.view else size,
        view,
        session.geometry,
        audience,
        ratio,
        session.dm_preview_upright,
    )


def paint_scene(
    painter: QPainter,
    session: MapSession,
    size: Size,
    color: str,
    audience: Audience,
    ratio: float = 1,
    grid_width: float = 1,
) -> None:
    painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
    if session.view is None or session.pixmap is None:
        return
    if audience is Audience.PLAYERS and (not session.shared or session.presentation_blocked):
        return
    try:
        paint_layers(
            painter,
            session,
            context_for(session, size, audience, ratio),
            color,
            grid_width,
            include_overlays=not session.presentation_blocked,
        )
    except OverlayRenderError as exc:
        painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
        session.fail(f"{exc} Player output is black and publication is blocked.")


def paint_layers(
    painter: QPainter,
    session: MapSession,
    context: RenderContext,
    color: str,
    grid_width: float = 1,
    *,
    include_overlays: bool = True,
    include_fog: bool = True,
) -> None:
    """Map, grid, overlays and fog in ``context``'s projection; overlay failures raise.

    The caller has already cleared the target; nothing here changes the session.
    """
    view, pixmap, audience = context.view, session.pixmap, context.audience
    if pixmap is None:
        raise ValueError("There is no prepared map.")
    size = context.viewport
    transform = context.transform(Space.MAP)
    if audience is Audience.PLAYERS:
        left, top, right, bottom = bm.visible_rect(view, session.image, size)
        source = QRectF(left, top, right - left, bottom - top)
    else:
        source = QRectF(pixmap.rect())
    painter.save()
    try:
        painter.setTransform(transform)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(source, pixmap, source)
    finally:
        painter.restore()
    if audience is Audience.PLAYERS:
        lines = bm.grid_lines(view, session.image, size)
        pen = QPen(QColor(color))
        if grid_width > 1:
            # Logical pixels, so the line looks the same under Windows display scaling.
            pen.setWidthF(grid_width)
        else:
            pen.setCosmetic(True)
        painter.setPen(pen)
        gl, gt, gr, gb = lines.bounds
        for x in lines.xs:
            painter.drawLine(QPointF(x, gt), QPointF(x, gb))
        for y in lines.ys:
            painter.drawLine(QPointF(gl, y), QPointF(gr, y))
    if include_overlays:
        draw_overlays(painter, session.overlays, context)
    if include_fog and session.fog_enabled:
        if session.fog_mask is None:
            painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
        else:
            painter.save()
            try:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                painter.setTransform(transform)
                if audience is Audience.DM:
                    painter.setOpacity(session.dm_opacity / 100)
                painter.drawImage(source, session.fog_mask, source)
            finally:
                painter.restore()
    if audience is Audience.DM:
        left, top, right, bottom = bm.visible_rect(view, session.image, session.viewport)
        painter.setPen(QPen(QColor("#ffd400"), 2))
        painter.drawRect(transform.mapRect(QRectF(left, top, right - left, bottom - top)))


def paint_ruler(painter: QPainter, session: MapSession, size: Size) -> None:
    painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
    spacing = bm.CM_PER_INCH * session.geometry.px_per_cm
    span = spacing * 10
    x, y = (size.width - span) / 2, size.height / 2
    painter.setPen(QPen(Qt.GlobalColor.white, 2))
    painter.drawLine(QPointF(x, y), QPointF(x + span, y))
    for i in range(11):
        painter.drawLine(QPointF(x + i * spacing, y - 15), QPointF(x + i * spacing, y + 15))
    painter.drawText(
        QRectF(0, y + 30, size.width, 80),
        Qt.AlignmentFlag.AlignCenter,
        "10 inches = 25.4 cm\nMeasure between the first and last tick.",
    )


class MapCanvas(QWidget):
    def __init__(self, session: MapSession, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session, self.grid_color = session, color
        self.grid_width = 1.0
        self.ruler = False
        self._drag: QPointF | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        session.changed.connect(self.update)
        session.projection_changed.connect(self._reset_drag)

    def _reset_drag(self) -> None:
        self._drag = None

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.session.set_viewport(Size(self.width(), self.height()))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            size = Size(self.width(), self.height())
            if self.ruler and self.session.shared and not self.session.presentation_blocked:
                paint_ruler(painter, self.session, size)
            else:
                paint_scene(
                    painter,
                    self.session,
                    size,
                    self.grid_color,
                    Audience.PLAYERS,
                    self.devicePixelRatioF(),
                    self.grid_width,
                )
        finally:
            painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.ruler:
            self._drag = event.position()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is not None:
            delta = event.position() - self._drag
            self._drag = event.position()
            self.session.pan(delta.x(), delta.y())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.ruler:
            steps = event.angleDelta().y() / 120
            if steps:
                point = event.position()
                self.session.zoom_at(bm.ZOOM_STEP**steps, point.x(), point.y())


class MapPreview(QWidget):
    def __init__(self, session: MapSession, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.ruler = False
        self._stroke: tuple[float, float] | None = None
        self._painting = False
        self._cursor: QPointF | None = None
        self._tool = session.tool
        self.setMinimumSize(240, 180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        session.changed.connect(self.update)
        session.changed.connect(self._sync_tool)
        session.shapes.changed.connect(self.update)
        session.shapes.changed.connect(self._sync_tool)
        session.shapes.aids_changed.connect(self.update)
        session.projection_changed.connect(self._reset_gesture)

    def _reset_gesture(self) -> None:
        self._stroke = None
        self._painting = False
        self._cursor = None

    def sizeHint(self) -> QSize:
        return QSize(640, 480)

    def _fog_tool(self) -> bool:
        """Whether the left button paints fog."""
        return self.session.fog_enabled and self.session.tool in FOG_TOOLS

    def _sync_tool(self) -> None:
        tool, previous = self.session.tool, self._tool
        self._tool = tool
        crosshair = tool in FOG_TOOLS or (is_shape_tool(tool) and tool != SELECT)
        self.setCursor(Qt.CursorShape.CrossCursor if crosshair else Qt.CursorShape.ArrowCursor)
        if not self._fog_tool():
            self._painting = False
            self._stroke = None
        if tool != previous and is_shape_tool(tool):
            # Del, Esc and Shift act on the focused preview, so a shape tool hands it focus.
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            size = Size(self.width(), self.height())
            if self.ruler:
                paint_ruler(painter, self.session, size)
                return
            ratio = self.devicePixelRatioF()
            paint_scene(painter, self.session, size, "", Audience.DM, ratio)
            if self.session.view is not None:
                context = context_for(self.session, size, Audience.DM, ratio)
                paint_aids(painter, self.session, context, self._cursor)
            if (
                self._cursor is not None
                and self._fog_tool()
                and self.to_image(self._cursor.x(), self._cursor.y()) is not None
            ):
                scale = transform_scale(context.transform(Space.MAP))
                radius = self.session.brush_outer_radius * scale
                painter.setPen(QPen(Qt.GlobalColor.white, 2))
                painter.drawEllipse(self._cursor, radius, radius)
                if 0 < self.session.brush_inner_radius < self.session.brush_outer_radius:
                    inner = self.session.brush_inner_radius * scale
                    painter.setPen(QPen(Qt.GlobalColor.white, 1, Qt.PenStyle.DashLine))
                    painter.drawEllipse(self._cursor, inner, inner)
        finally:
            painter.end()

    def to_image(self, x: float, y: float) -> tuple[float, float] | None:
        if self.session.view is None or min(self.width(), self.height()) <= 0:
            return None
        context = context_for(self.session, Size(self.width(), self.height()), Audience.DM)
        point = context.from_target(Space.MAP, QPointF(x, y))
        if 0 <= point.x() < self.session.image.width and 0 <= point.y() < self.session.image.height:
            return point.x(), point.y()
        return None

    def _paint(self, point: tuple[float, float]) -> None:
        try:
            self.session.paint_fog(
                self._stroke or point,
                point,
                self.session.brush_diameter,
                reveal=self.session.tool == "reveal",
                inner_radius=self.session.brush_inner_radius,
            )
        except (MemoryError, RuntimeError) as exc:
            self._painting = False
            self.session.fail(f"Fog painting failed. Player output is black. {exc}")
        self._stroke = point

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.ruler:
            return
        point = self.to_image(event.position().x(), event.position().y())
        if event.button() == Qt.MouseButton.RightButton:
            if point is not None:
                self.session.center_on(*point)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._fog_tool():
            self._painting = point is not None
            self._stroke = point
            if point is not None:
                self._paint(point)
        elif is_shape_tool(self.session.tool):
            mapped = self._grid_event(event)
            if mapped is not None:
                self.session.shapes.press(
                    mapped[0], tolerance=mapped[1], constrain=self._shift(event)
                )
        elif point is not None:
            self.session.center_on(*point)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._cursor = event.position()
        if self._fog_tool():
            self.update()
        buttons = event.buttons()
        if self.ruler:
            return
        if is_shape_tool(self.session.tool) and not buttons & Qt.MouseButton.RightButton:
            self._shape_move(event)
            return
        if not buttons & (Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton):
            return
        point = self.to_image(event.position().x(), event.position().y())
        if buttons & Qt.MouseButton.RightButton:
            # Right-drag pans; a concurrent left stroke resumes from the new pointer position.
            self._stroke = None
            if point is not None:
                self.session.center_on(*point)
        elif self._fog_tool():
            if self._painting:
                if point is not None:
                    self._paint(point)
                self._stroke = point
        elif point is not None:
            self.session.center_on(*point)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._painting = False
            self._stroke = None
            if not self.ruler and is_shape_tool(self.session.tool):
                mapped = self._grid_event(event)
                if mapped is not None:
                    self.session.shapes.release(mapped[0])

    def _grid_event(self, event: QMouseEvent) -> tuple[QPointF, float] | None:
        """The pointer in grid units and the click slop in cells."""
        if self.session.view is None or min(self.width(), self.height()) <= 0:
            return None
        context = context_for(self.session, Size(self.width(), self.height()), Audience.DM)
        scale = transform_scale(context.transform(Space.GRID))
        return context.from_target(Space.GRID, event.position()), SELECT_SLOP_PX / scale

    @staticmethod
    def _shift(event: QMouseEvent | QKeyEvent) -> bool:
        return bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

    def _shape_move(self, event: QMouseEvent) -> None:
        mapped = self._grid_event(event)
        if mapped is None:
            return
        point, tolerance = mapped
        shapes = self.session.shapes
        shapes.move(point, constrain=self._shift(event))
        if self.session.tool == SELECT:
            over = shapes.pending or shapes.hit_test(point, tolerance) is not None
            self.setCursor(Qt.CursorShape.SizeAllCursor if over else Qt.CursorShape.ArrowCursor)

    def _shapes_live(self) -> bool:
        return not self.ruler and self.session.shared

    def event(self, event: QEvent) -> bool:
        # Esc cancels a half-drawn shape, so claim it before a window-wide Esc shortcut can.
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
            and self._shapes_live()
            and self.session.shapes.pending
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        shapes = self.session.shapes
        key = event.key()
        handled = False
        if self._shapes_live():
            if key == Qt.Key.Key_Shift:
                shapes.set_constrain(True)
                handled = True
            elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                handled = shapes.delete_selected()
            elif key == Qt.Key.Key_Escape:
                handled = shapes.cancel()
        if handled:
            event.accept()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Shift:
            self.session.shapes.set_constrain(False)
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.session.shapes.set_constrain(False)
        super().focusOutEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        event.accept()

    def leaveEvent(self, event: object) -> None:
        self._cursor = None
        self._stroke = None
        self.session.shapes.leave()
        self.update()


class BattleMapWindow(QWidget):
    closed = Signal()

    def __init__(self, session: MapSession, color: str) -> None:
        super().__init__(None, Qt.WindowType.Window)
        self.session = session
        self.canvas = MapCanvas(session, color, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize(960, 540)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if self.canvas.ruler:
            return
        sx, sy = self.session.viewport.width * 0.1, self.session.viewport.height * 0.1
        actions: dict[Qt.Key, Callable[[], None]] = {
            Qt.Key.Key_Plus: lambda: self.session.zoom(1),
            Qt.Key.Key_Equal: lambda: self.session.zoom(1),
            Qt.Key.Key_Minus: lambda: self.session.zoom(-1),
            Qt.Key.Key_BracketRight: lambda: self.session.cell(1),
            Qt.Key.Key_BracketLeft: lambda: self.session.cell(-1),
            Qt.Key.Key_G: self.session.toggle_grid,
            Qt.Key.Key_F: self.session.fit,
            Qt.Key.Key_Left: lambda: self.session.pan(sx, 0),
            Qt.Key.Key_Right: lambda: self.session.pan(-sx, 0),
            Qt.Key.Key_Up: lambda: self.session.pan(0, sy),
            Qt.Key.Key_Down: lambda: self.session.pan(0, -sy),
        }
        action = actions.get(Qt.Key(event.key()))
        if action is None:
            super().keyPressEvent(event)
        else:
            action()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closed.emit()
        super().closeEvent(event)
