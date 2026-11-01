"""Player display selection and physical calibration."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
)

from ..controller import Controller, screen_key


class DisplayPanel(QGroupBox):
    def __init__(self, controller: Controller) -> None:
        super().__init__("Player display and physical calibration")
        self.controller = controller
        self.settings = controller.session.settings
        self.screen_combo = QComboBox()
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(10, 1000)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" cm")
        self.width_spin.setValue(self.settings.width_cm())
        self.width_spin.setToolTip("Measure the visible picture width, not the bezel or diagonal.")
        self.ruler_button = QPushButton("Show ruler on player display")
        self.ruler_button.setToolTip(
            "Shows the calibration ruler on the selected screen immediately."
        )
        self.ruler_button.clicked.connect(controller.show_ruler)
        note = QLabel(
            "Use native resolution and disable overscan. Show the ruler, then measure "
            "10 cells = 25.4 cm on the player screen. A different TV needs its width checked."
        )
        note.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Screen", self.screen_combo)
        form.addRow("Picture width", self.width_spin)
        form.addRow(self.ruler_button)
        form.addRow(note)
        self.screen_combo.activated.connect(self.select_screen)
        self.width_spin.editingFinished.connect(
            lambda: controller.apply_width(self.width_spin.value())
        )
        controller.screens_changed.connect(self.refresh_screens)
        self.refresh_screens()

    def refresh_screens(self) -> None:
        with QSignalBlocker(self.screen_combo):
            self.screen_combo.clear()
            self.screen_combo.addItem("Automatic (another screen)", "auto")
            self.screen_combo.addItem("In a window", "window")
            for screen in QGuiApplication.screens():
                geometry = screen.geometry()
                self.screen_combo.addItem(
                    f"{screen.name()} ({geometry.width()} x {geometry.height()} logical px)",
                    screen_key(screen),
                )
            index = self.screen_combo.findData(self.settings.text("screen", "auto"))
            self.screen_combo.setCurrentIndex(max(0, index))

    def select_screen(self, index: int) -> None:
        preference: object = self.screen_combo.itemData(index)
        if isinstance(preference, str):
            self.controller.select_screen(preference)
