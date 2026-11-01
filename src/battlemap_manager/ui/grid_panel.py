"""Zoom, physical grid cells, grid appearance and grid offset."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import model as bm
from ..controller import Controller
from ..settings import MAX_GRID_WIDTH, MIN_GRID_WIDTH
from .widgets import SliderField


class GridPanel(QGroupBox):
    def __init__(self, controller: Controller) -> None:
        super().__init__("Grid and view")
        self.controller = controller
        self.session = session = controller.session
        self.settings = session.settings
        self.buttons: dict[str, QPushButton] = {}
        self.color_dialog: QColorDialog | None = None
        layout = QVBoxLayout(self)
        layout.addLayout(
            self._button_row(
                ("Zoom -", lambda: session.zoom(-1)),
                ("Zoom +", lambda: session.zoom(1)),
                ("Fit", session.fit),
            )
        )
        self.zoom_label = QLabel()
        layout.addWidget(self.zoom_label)
        layout.addLayout(
            self._button_row(
                ("Cells -", lambda: session.cell(-1)),
                ("Cells +", lambda: session.cell(1)),
                ("1 inch", session.reset_cell),
            )
        )
        self.cell_label = QLabel()
        self.cell_label.setWordWrap(True)
        layout.addWidget(self.cell_label)
        self.grid_check = QCheckBox("Show square grid")
        self.grid_check.toggled.connect(session.set_grid)
        layout.addWidget(self.grid_check)
        form = QFormLayout()
        self.color_button = QPushButton("Grid color...")
        self.color_button.clicked.connect(self.choose_color)
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSuffix(" %")
        self.opacity_spin.valueChanged.connect(self.set_grid_opacity)
        self.opacity_field = SliderField(self.opacity_spin, 0, 100)
        form.addRow(self.color_button)
        form.addRow("Grid opacity", self.opacity_field)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setDecimals(1)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setRange(MIN_GRID_WIDTH, MAX_GRID_WIDTH)
        self.width_spin.setSuffix(" px")
        self.width_spin.setToolTip(
            "Grid line thickness on the player display (logical pixels). Saved for all maps."
        )
        self.width_spin.setValue(self.settings.grid_width())
        self.width_spin.valueChanged.connect(self.set_grid_width)
        self.width_field = SliderField(self.width_spin, MIN_GRID_WIDTH, MAX_GRID_WIDTH)
        form.addRow("Grid line width", self.width_field)
        self.offset_fields: dict[str, SliderField] = {}
        self.offset_spins: dict[str, QDoubleSpinBox] = {}
        for axis, label in (("x", "Grid offset X"), ("y", "Grid offset Y")):
            spin = QDoubleSpinBox()
            self.offset_spins[axis] = spin
            spin.setDecimals(1)
            spin.setRange(0, bm.MAX_CELL_PX)
            spin.setSuffix(" px")
            spin.setToolTip(
                f"Shift the grid {'right' if axis == 'x' else 'down'} to align it with the "
                "map. 0 to one cell; saved per map."
            )
            spin.valueChanged.connect(self.set_grid_offset)
            self.offset_fields[axis] = SliderField(spin, 0, bm.MAX_CELL_PX)
            form.addRow(label, self.offset_fields[axis])
        layout.addLayout(form)

    def _button_row(self, *actions: tuple[str, Callable[[], object]]) -> QHBoxLayout:
        row = QHBoxLayout()
        for label, action in actions:
            button = QPushButton(label)
            button.clicked.connect(action)
            row.addWidget(button)
            self.buttons[label] = button
        return row

    def set_grid_offset(self, *_: object) -> None:
        self.session.set_grid_offset(self.offset_spins["x"].value(), self.offset_spins["y"].value())

    def choose_color(self) -> None:
        """Modal picker that previews live on the player display; Cancel restores."""
        original = QColor(self.settings.grid_color())
        dialog = QColorDialog(original, self)
        dialog.setWindowTitle("Grid color")
        # The native Windows picker does not report changes until it closes.
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        self.color_dialog = dialog

        def with_grid_alpha(color: QColor) -> QColor:
            color = QColor(color)
            color.setAlpha(original.alpha())
            return color

        dialog.currentColorChanged.connect(lambda color: self.preview_color(with_grid_alpha(color)))
        try:
            accepted = dialog.exec() == QColorDialog.DialogCode.Accepted
            chosen = dialog.selectedColor()
        finally:
            self.color_dialog = None
            dialog.deleteLater()
        if accepted and chosen.isValid():
            self.apply_color(with_grid_alpha(chosen))
        else:
            self.preview_color(original)

    def preview_color(self, color: QColor) -> None:
        """Shows ``color`` on the player grid without saving it."""
        window = self.controller.window
        if window is not None and color.isValid():
            window.canvas.grid_color = color.name(QColor.NameFormat.HexArgb)
            window.canvas.update()

    def apply_color(self, color: QColor) -> None:
        if self.settings.set("grid_color", color.name(QColor.NameFormat.HexArgb)):
            if self.controller.window is not None:
                self.controller.window.canvas.grid_color = self.settings.grid_color()
            self.session.changed.emit()

    def set_grid_opacity(self, value: int) -> None:
        color = QColor(self.settings.grid_color())
        color.setAlpha(round(value * 255 / 100))
        self.apply_color(color)

    def set_grid_width(self, value: float) -> None:
        if self.settings.set("grid_width", value):
            if self.controller.window is not None:
                self.controller.window.canvas.grid_width = self.settings.grid_width()
            self.session.changed.emit()

    def sync(self, enabled: bool) -> None:
        view = self.session.view
        self.setEnabled(enabled)
        self.grid_check.setEnabled(enabled)
        with QSignalBlocker(self.grid_check):
            self.grid_check.setChecked(bool(view and view.grid))
        with QSignalBlocker(self.opacity_spin):
            self.opacity_spin.setValue(
                round(QColor(self.settings.grid_color()).alpha() * 100 / 255)
            )
        self.opacity_field.refresh()
        if view is None:
            self.zoom_label.clear()
            self.cell_label.clear()
            return
        self.zoom_label.setText(f"Image zoom: {view.zoom * 100:.1f}%")
        cm = view.cell_px / self.session.geometry.px_per_cm
        self.cell_label.setText(f"Cell: {cm:.3f} cm ({view.cell_px:.2f} logical px)")
        for axis, fraction in (("x", view.grid_offset_x), ("y", view.grid_offset_y)):
            field, spin = self.offset_fields[axis], self.offset_spins[axis]
            field.set_maximum(round(view.cell_px, 1))
            with QSignalBlocker(spin):
                spin.setValue(fraction * view.cell_px)
            field.refresh()
