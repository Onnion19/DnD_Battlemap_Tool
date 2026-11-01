"""Icon toolbar selecting the left-button preview tool."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QToolBar

from ..session import MapSession

TOOLS = (
    ("pan", "Pan", "Pan: click or drag to recenter the image. Right-drag always pans."),
    ("hide", "Add fog", "Brush add fog: increases fog toward the target opacity."),
    ("reveal", "Remove fog", "Brush remove fog: reduces fog toward the target opacity."),
)


def tool_icon(kind: str, color: QColor) -> QIcon:
    """Draws theme-coloured tool icons so packaging needs no image assets."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if kind == "pan":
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
    else:
        if kind == "hide":
            painter.setBrush(QColor(color.red(), color.green(), color.blue(), 150))
        else:
            painter.setPen(QPen(color, 4, Qt.PenStyle.DashLine))
        painter.drawEllipse(QPointF(22, 42), 17, 17)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(56, 8, 38, 26)
        painter.setPen(pen)
        painter.drawLine(48, 46, 60, 46)
        if kind == "hide":
            painter.drawLine(54, 40, 54, 52)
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
        icon_color = self.palette().color(QPalette.ColorRole.WindowText)
        for key, name, tip in TOOLS:
            action = QAction(tool_icon(key, icon_color), name, self)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(lambda _=False, key=key: self.set_tool(key))
            self.group.addAction(action)
            self.addAction(action)
            self.actions_by_tool[key] = action

    def set_tool(self, tool: str) -> None:
        if tool != "pan" and not self.session.fog_enabled:
            tool = "pan"
        self.session.tool = tool
        self.session.changed.emit()

    def sync(self, enabled: bool) -> None:
        self.setEnabled(enabled)
        for key, action in self.actions_by_tool.items():
            action.setEnabled(key == "pan" or self.session.fog_enabled)
        self.actions_by_tool[self.session.tool].setChecked(True)
