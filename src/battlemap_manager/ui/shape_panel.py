"""Look of the shapes: border width, border color, interior color and interior opacity."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
)

from ..session import MapSession
from ..shapes import MAX_BORDER_PX, ShapeStyle
from .color_dialog import ColorPicker
from .widgets import SliderField, percent_spin

SWATCH = QSize(26, 14)


def swatch(color: str) -> QIcon:
    """A small color chip with a thin outline so white and black stay visible."""
    pixmap = QPixmap(SWATCH * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setPen(QColor("#808080"))
        painter.setBrush(QColor(color))
        painter.drawRect(0, 0, pixmap.width() - 1, pixmap.height() - 1)
    finally:
        painter.end()
    return QIcon(pixmap)


class ShapePanel(QGroupBox):
    """Edits the selected shape, or the look of the next shapes when none is selected."""

    def __init__(self, session: MapSession) -> None:
        super().__init__("Shapes")
        self.session = session
        self.shapes = session.shapes
        self._swatch_colors: dict[QPushButton, str] = {}
        self.picker = ColorPicker(self)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.border_spin = QSpinBox()
        self.border_spin.setRange(0, round(MAX_BORDER_PX))
        self.border_spin.setSuffix(" px")
        self.border_spin.setToolTip(
            "Border width on the player display; 0 draws no border. It applies to the "
            "selected shape and to the next ones."
        )
        self.border_spin.valueChanged.connect(self.set_border_width)
        self.border_field = SliderField(self.border_spin, 0, MAX_BORDER_PX)
        self.fill_spin = percent_spin(
            "Interior opacity: 0% leaves the map visible, 100% covers it. It applies to the "
            "selected shape and to the next ones."
        )
        self.fill_spin.valueChanged.connect(self.set_fill_opacity)
        self.fill_field = SliderField(self.fill_spin, 0, 100)
        self.border_button = self._color_button(
            "Border color...", "Shape border color", self.choose_border_color
        )
        self.fill_button = self._color_button(
            "Interior color...", "Shape interior color", self.choose_fill_color
        )
        colors = QHBoxLayout()
        colors.addWidget(self.border_button)
        colors.addWidget(self.fill_button)
        form = QFormLayout(self)
        form.addRow(self.status_label)
        form.addRow("Border width", self.border_field)
        form.addRow(colors)
        form.addRow("Interior opacity", self.fill_field)

    def _color_button(self, text: str, name: str, action: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setAccessibleName(name)
        button.setIconSize(SWATCH)
        button.clicked.connect(action)
        return button

    def set_border_width(self, value: int) -> None:
        self.shapes.set_style(replace(self.shapes.style, border_px=float(value)))

    def set_fill_opacity(self, value: int) -> None:
        self.shapes.set_style(replace(self.shapes.style, fill_opacity=value))

    def choose_border_color(self) -> None:
        self._pick(
            "Shape border color",
            self.shapes.style.border_color,
            lambda style, color: replace(style, border_color=color),
        )

    def choose_fill_color(self) -> None:
        self._pick(
            "Shape interior color",
            self.shapes.style.fill_color,
            lambda style, color: replace(style, fill_color=color),
        )

    def _pick(
        self, title: str, current: str, restyle: Callable[[ShapeStyle, str], ShapeStyle]
    ) -> None:
        """Modal picker that restyles live; OK keeps the color and Cancel restores it."""
        original = self.shapes.style

        def show(color: QColor) -> None:
            self.shapes.set_style(restyle(original, color.name(QColor.NameFormat.HexRgb)))

        chosen = self.picker.pick(title, QColor(current), show)
        if chosen is not None:
            show(chosen)

    def describe(self) -> str:
        shape = self.shapes.selected
        if not self.session.shared:
            return "Show the map on the player display to draw shapes."
        if shape is None:
            return "No shape selected. New shapes start with this look."
        return f"Selected: {shape.describe()}. Changes also apply to new shapes."

    def sync(self, enabled: bool) -> None:
        style = self.shapes.style
        self.setEnabled(enabled and self.session.shared)
        self.status_label.setText(self.describe())
        with QSignalBlocker(self.border_spin):
            self.border_spin.setValue(round(style.border_px))
        with QSignalBlocker(self.fill_spin):
            self.fill_spin.setValue(style.fill_opacity)
        for field in (self.border_field, self.fill_field):
            field.refresh()
        swatches = (
            (self.border_button, style.border_color),
            (self.fill_button, style.fill_color),
        )
        for button, color in swatches:
            if self._swatch_colors.get(button) != color:
                button.setIcon(swatch(color))
                button.setToolTip(f"{color}. The picker previews live; Cancel restores the color.")
                self._swatch_colors[button] = color
