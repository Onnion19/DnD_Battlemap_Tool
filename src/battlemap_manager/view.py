"""Raster player canvas and fitted DM preview."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QContextMenuEvent,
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
from .overlays import Audience, OverlayRenderError, RenderContext, Space
from .overlays import render_overlays as draw_overlays
from .session import MapSession


def context_for(
    session: MapSession, size: Size, audience: Audience, ratio: float = 1
) -> RenderContext:
    if session.view is None:
        raise ValueError("There is no prepared view.")
    return RenderContext(
        session.image, size, session.viewport, session.view, session.geometry, audience, ratio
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
    view, pixmap = session.view, session.pixmap
    if view is None or pixmap is None:
        return
    if audience is Audience.PLAYERS and (not session.shared or session.presentation_blocked):
        return
    context = context_for(session, size, audience, ratio)
    area = context.image_rect()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if audience is Audience.DM:
        painter.drawPixmap(area, pixmap, QRectF(pixmap.rect()))
    else:
        left, top, right, bottom = bm.visible_rect(view, session.image, size)
        ox, oy = bm.image_origin(view, size)
        area = QRectF(
            ox + left * view.zoom,
            oy + top * view.zoom,
            (right - left) * view.zoom,
            (bottom - top) * view.zoom,
        )
        painter.drawPixmap(area, pixmap, QRectF(left, top, right - left, bottom - top))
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
    if not session.presentation_blocked:
        try:
            draw_overlays(painter, session.overlays, context)
        except OverlayRenderError as exc:
            painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
            session.fail(f"{exc} Player output is black and publication is blocked.")
            return
    if session.fog_enabled:
        if session.fog_mask is None:
            painter.fillRect(QRectF(0, 0, size.width, size.height), Qt.GlobalColor.black)
        else:
            painter.save()
            try:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                if audience is Audience.DM:
                    painter.setOpacity(session.dm_opacity / 100)
                    painter.drawImage(area, session.fog_mask)
                else:
                    left, top, right, bottom = bm.visible_rect(view, session.image, size)
                    painter.drawImage(
                        area, session.fog_mask, QRectF(left, top, right - left, bottom - top)
                    )
            finally:
                painter.restore()
    if audience is Audience.DM:
        scale = context.transform(Space.MAP).m11()
        left, top, right, bottom = bm.visible_rect(view, session.image, session.viewport)
        painter.setPen(QPen(QColor("#ffd400"), 2))
        painter.drawRect(
            QRectF(
                area.left() + left * scale,
                area.top() + top * scale,
                (right - left) * scale,
                (bottom - top) * scale,
            )
        )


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
        self.setMinimumSize(240, 180)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        session.changed.connect(self.update)
        session.changed.connect(self._sync_tool)

    def sizeHint(self) -> QSize:
        return QSize(640, 480)

    def _sync_tool(self) -> None:
        self.setCursor(
            Qt.CursorShape.ArrowCursor if self.session.tool == "pan" else Qt.CursorShape.CrossCursor
        )
        if not self.session.fog_enabled or self.session.tool == "pan":
            self._painting = False
            self._stroke = None

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            size = Size(self.width(), self.height())
            if self.ruler:
                paint_ruler(painter, self.session, size)
                return
            paint_scene(painter, self.session, size, "", Audience.DM, self.devicePixelRatioF())
            if (
                self._cursor is not None
                and self.session.fog_enabled
                and (
                    self.session.tool != "pan"
                    and self.to_image(self._cursor.x(), self._cursor.y()) is not None
                )
            ):
                scale = min(
                    size.width / self.session.image.width, size.height / self.session.image.height
                )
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
        return bm.preview_point(x, y, self.session.image, Size(self.width(), self.height()))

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
        if self.session.fog_enabled and self.session.tool != "pan":
            self._painting = point is not None
            self._stroke = point
            if point is not None:
                self._paint(point)
        elif point is not None:
            self.session.center_on(*point)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._cursor = event.position()
        self.update()
        buttons = event.buttons()
        if self.ruler or not buttons & (Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton):
            return
        point = self.to_image(event.position().x(), event.position().y())
        if buttons & Qt.MouseButton.RightButton:
            # Right-drag pans; a concurrent left stroke resumes from the new pointer position.
            self._stroke = None
            if point is not None:
                self.session.center_on(*point)
        elif self.session.fog_enabled and self.session.tool != "pan":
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

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        event.accept()

    def leaveEvent(self, event: object) -> None:
        self._cursor = None
        self._stroke = None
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
