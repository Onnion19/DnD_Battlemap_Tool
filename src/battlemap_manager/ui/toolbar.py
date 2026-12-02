"""Icon toolbar selecting the left-button preview tool and running shape commands."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QToolBar

from ..session import MapSession
from ..shapes import SHAPE_TYPES, GenericShape
from ..tools import EDIT, ROTATE_CCW, ROTATE_CW, SELECT

TOOLS = (
    ("pan", "Pan", "Pan: click or drag to recenter the image. Right-drag always pans."),
    ("hide", "Add fog", "Brush add fog: increases fog toward the target opacity."),
    ("reveal", "Remove fog", "Brush remove fog: reduces fog toward the target opacity."),
)
SELECT_TOOL = (
    SELECT,
    "Select",
    "Select: click a shape to select it, drag it to move it. Del removes it. "
    "Click empty space to deselect.",
)
EDIT_TOOL = (
    EDIT,
    "Edit size",
    "Edit size: redraw the selected shape. Click its anchor, then set the new size.",
)
DELETE_TIP = "Delete shape: removes the selected shape (Del)."
CLEAR_TIP = "Remove all shapes from the map."

ICON_SIZE = 64
SHAPE_ICON_MARGIN = 8


def _pen(color: QColor, width: float = 5) -> QPen:
    return QPen(
        color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
    )


def _paint_pan(painter: QPainter, color: QColor) -> None:
    painter.drawLine(32, 8, 32, 56)
    painter.drawLine(8, 32, 56, 32)
    for tip, a, b in (
        ((32, 6), (24, 15), (40, 15)),
        ((32, 58), (24, 49), (40, 49)),
        ((6, 32), (15, 24), (15, 40)),
        ((58, 32), (49, 24), (49, 40)),
    ):
        path = QPainterPath(QPointF(*a))
        path.lineTo(QPointF(*tip))
        path.lineTo(QPointF(*b))
        painter.drawPath(path)


def _paint_brush(painter: QPainter, color: QColor, *, hide: bool) -> None:
    if hide:
        painter.setBrush(QColor(color.red(), color.green(), color.blue(), 150))
    else:
        painter.setPen(QPen(color, 4, Qt.PenStyle.DashLine))
    painter.drawEllipse(QPointF(22, 42), 17, 17)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(56, 8, 38, 26)
    painter.setPen(_pen(color))
    painter.drawLine(48, 46, 60, 46)
    if hide:
        painter.drawLine(54, 40, 54, 52)


def _paint_select(painter: QPainter, color: QColor) -> None:
    corners = ((16, 8), (16, 50), (27, 40), (35, 57), (43, 53), (35, 37), (49, 37))
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([QPointF(*corner) for corner in corners]))


def _paint_edit(painter: QPainter, color: QColor) -> None:
    painter.translate(32, 32)
    painter.rotate(45)
    painter.setPen(_pen(color, 4))
    painter.drawRect(QRectF(-6, -26, 12, 34))
    painter.drawLine(QPointF(-6, -16), QPointF(6, -16))
    painter.drawPolygon(QPolygonF([QPointF(-6, 8), QPointF(6, 8), QPointF(0, 24)]))


def _paint_delete(painter: QPainter, color: QColor) -> None:
    painter.drawLine(12, 18, 52, 18)
    handle = ((26, 18), (26, 10), (38, 10), (38, 18))
    painter.drawPolyline(QPolygonF([QPointF(*point) for point in handle]))
    bin_outline = ((18, 24), (22, 55), (42, 55), (46, 24))
    painter.drawPolyline(QPolygonF([QPointF(*point) for point in bin_outline]))
    painter.drawLine(29, 30, 29, 48)
    painter.drawLine(35, 30, 35, 48)


def _paint_clear(painter: QPainter, color: QColor) -> None:
    painter.setPen(_pen(color, 4))
    painter.drawEllipse(QPointF(24, 26), 15, 15)
    painter.drawRect(QRectF(30, 30, 25, 25))
    painter.setPen(_pen(color, 7))
    painter.drawLine(8, 56, 56, 8)


def _paint_rotate(painter: QPainter, color: QColor, *, clockwise: bool) -> None:
    if not clockwise:
        painter.translate(64, 0)
        painter.scale(-1, 1)
    path = QPainterPath()
    path.arcMoveTo(QRectF(12, 12, 40, 40), 90)
    path.arcTo(QRectF(12, 12, 40, 40), 90, -270)
    painter.drawPath(path)
    arrow = QPainterPath(QPointF(4, 42))
    arrow.lineTo(12, 32)
    arrow.lineTo(21, 40)
    painter.drawPath(arrow)


def _paint_shape(painter: QPainter, color: QColor, shape: GenericShape) -> None:
    """Draws a kind's own sample geometry, so a new kind gets a matching icon for free."""
    side = ICON_SIZE - 2 * SHAPE_ICON_MARGIN
    painter.translate(SHAPE_ICON_MARGIN, SHAPE_ICON_MARGIN)
    painter.scale(side, side)
    painter.setPen(
        QPen(
            color,
            5 / side,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.MiterJoin,
        )
    )
    painter.setBrush(QColor(color.red(), color.green(), color.blue(), 90))
    shape.paint(painter)


_PAINTERS: dict[str, Callable[[QPainter, QColor], None]] = {
    "pan": _paint_pan,
    "hide": partial(_paint_brush, hide=True),
    "reveal": partial(_paint_brush, hide=False),
    SELECT: _paint_select,
    EDIT: _paint_edit,
    "delete": _paint_delete,
    "clear": _paint_clear,
    ROTATE_CW: partial(_paint_rotate, clockwise=True),
    ROTATE_CCW: partial(_paint_rotate, clockwise=False),
}


def tool_icon(kind: str, color: QColor) -> QIcon:
    """Draws theme-colored tool icons so packaging needs no image assets.

    ``kind`` is a built-in tool or command name, or the key of a registered shape kind.
    """
    shape = SHAPE_TYPES.get(kind)
    if shape is None and kind not in _PAINTERS:
        raise ValueError(f"There is no icon for {kind!r}.")
    pixmap = QPixmap(ICON_SIZE, ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(_pen(color))
        if shape is not None:
            _paint_shape(painter, color, shape.sample())
        else:
            _PAINTERS[kind](painter, color)
    finally:
        painter.end()
    return QIcon(pixmap)


class ToolBar(QToolBar):
    def __init__(self, session: MapSession) -> None:
        super().__init__("Preview tools")
        self.session = session
        self.setIconSize(QSize(24, 24))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setAccessibleName("DM preview tools")
        self.group = QActionGroup(self)
        self.group.setExclusive(True)
        self.actions_by_tool: dict[str, QAction] = {}
        self._icon_color = self.palette().color(QPalette.ColorRole.WindowText)
        for key, name, tip in TOOLS:
            self._add_tool(key, name, tip)
        self.addSeparator()
        self._add_tool(*SELECT_TOOL)
        # Built from the registry, so a registered shape kind gets its button with no edits here.
        for kind in SHAPE_TYPES.values():
            self._add_tool(kind.kind, kind.title, f"{kind.title}: {kind.tip}")
        self._add_tool(*EDIT_TOOL)
        self.addSeparator()
        self.delete_action = self._add_command("delete", "Delete shape", DELETE_TIP)
        self.delete_action.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        self.delete_action.triggered.connect(self.delete_shape)
        self.clear_action = self._add_command("clear", "Remove all shapes", CLEAR_TIP)
        self.clear_action.triggered.connect(self.remove_shapes)
        self.addSeparator()
        self.rotate_ccw_action = self._add_command(
            ROTATE_CCW,
            "Rotate counterclockwise",
            "Rotate the map, fog, grid and shapes 90 degrees counterclockwise.",
        )
        self.rotate_ccw_action.triggered.connect(lambda: session.rotate(-1))
        self.rotate_cw_action = self._add_command(
            ROTATE_CW,
            "Rotate clockwise",
            "Rotate the map, fog, grid and shapes 90 degrees clockwise.",
        )
        self.rotate_cw_action.triggered.connect(lambda: session.rotate(1))

    def _add_tool(self, key: str, name: str, tip: str) -> None:
        action = QAction(tool_icon(key, self._icon_color), name, self)
        action.setCheckable(True)
        action.setToolTip(tip)
        action.triggered.connect(lambda _=False, key=key: self.set_tool(key))
        self.group.addAction(action)
        self.addAction(action)
        self.actions_by_tool[key] = action

    def _add_command(self, key: str, name: str, tip: str) -> QAction:
        action = QAction(tool_icon(key, self._icon_color), name, self)
        action.setToolTip(tip)
        self.addAction(action)
        return action

    def set_tool(self, tool: str) -> None:
        self.session.set_tool(tool)
        self._check(self.session.tool)

    def delete_shape(self) -> None:
        self.session.shapes.delete_selected()

    def remove_shapes(self) -> None:
        self.session.shapes.remove_all()

    def _check(self, tool: str) -> None:
        action = self.actions_by_tool.get(tool)
        if action is not None:
            action.setChecked(True)

    def sync(self, enabled: bool) -> None:
        self.setEnabled(enabled)
        self.rotate_cw_action.setEnabled(enabled)
        self.rotate_ccw_action.setEnabled(enabled)
        session = self.session
        for key, action in self.actions_by_tool.items():
            action.setEnabled(session.tool_available(key))
        self.delete_action.setEnabled(session.shared and session.shapes.selected is not None)
        self.clear_action.setEnabled(session.shared and session.shapes.count > 0)
        self._check(session.tool)
