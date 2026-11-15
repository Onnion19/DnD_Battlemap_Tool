"""Reusable small widgets."""

from __future__ import annotations

import math

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QSlider, QSpinBox, QWidget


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
