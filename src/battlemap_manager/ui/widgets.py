"""Reusable small widgets."""

from __future__ import annotations

import math

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def percent_spin(tooltip: str = "") -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setSuffix(" %")
    spin.setToolTip(tooltip)
    return spin


class SliderField(QWidget):
    """Slider with a linked number box; the number box stays the source of truth."""

    def __init__(self, spin: QSpinBox | QDoubleSpinBox, minimum: float, maximum: float) -> None:
        super().__init__()
        self.spin = spin
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(minimum), round(maximum))
        self.slider.setToolTip(spin.toolTip())
        self.slider.setAccessibleName(spin.toolTip())
        spin.setFixedWidth(112)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider, 1)
        layout.addWidget(spin)
        self.slider.valueChanged.connect(self._slider_moved)
        spin.valueChanged.connect(self.refresh)
        self.refresh()

    def _slider_moved(self, value: int) -> None:
        self.spin.setValue(value)
        # The number box may clamp (e.g. inner radius limited by outer radius).
        self.refresh()

    def refresh(self, *_: object) -> None:
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(self.spin.value()))

    def set_maximum(self, maximum: float) -> None:
        with QSignalBlocker(self.spin), QSignalBlocker(self.slider):
            if isinstance(self.spin, QDoubleSpinBox):
                self.spin.setMaximum(maximum)
            else:
                self.spin.setMaximum(math.floor(maximum))
            self.slider.setMaximum(max(self.slider.minimum(), math.ceil(maximum)))


class CollapsibleSection(QWidget):
    """A panel under a clickable title header that hides or shows the panel.

    The panel's group-box title moves to the header so it is not shown twice.
    """

    expanded_changed = Signal(bool)

    def __init__(self, panel: QGroupBox) -> None:
        super().__init__()
        self.panel = panel
        self.title = panel.title()
        panel.setTitle("")
        self.header = QToolButton()
        self.header.setText(self.title)
        self.header.setAutoRaise(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        font = self.header.font()
        font.setBold(True)
        self.header.setFont(font)
        self._expanded = True
        self.header.clicked.connect(lambda: self.set_expanded(not self._expanded))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(panel)
        self._update_header()

    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self.panel.setVisible(expanded)
        self._update_header()
        self.expanded_changed.emit(expanded)

    def _update_header(self) -> None:
        expanded = self.expanded
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        action = "collapse" if expanded else "expand"
        self.header.setToolTip(f"Click to {action} {self.title}.")
        self.header.setAccessibleName(f"{self.title} ({'expanded' if expanded else 'collapsed'})")
