"""Transient fog: enable switch, brush radii, opacity targets and DM opacity."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QSpinBox

from ..session import MapSession
from .widgets import SliderField

BRUSH_MIN = 1.0
BRUSH_MAX = 250.0


def percent_spin(tooltip: str = "") -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setSuffix(" %")
    spin.setToolTip(tooltip)
    return spin


def radius_spin(tooltip: str) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(BRUSH_MIN, BRUSH_MAX)
    spin.setDecimals(1)
    spin.setValue(40)
    spin.setSuffix(" px")
    spin.setToolTip(tooltip)
    return spin


class FogPanel(QGroupBox):
    def __init__(self, session: MapSession) -> None:
        super().__init__("Transient fog of war")
        self.session = session
        self.fog_check = QCheckBox("Enable fog (resets to full black)")
        self.fog_check.setToolTip("OFF reveals the full shared map; ON resets it to black.")
        self.fog_check.setAccessibleName("Fog; enabling resets to black")
        self.fog_check.toggled.connect(session.set_fog)
        self.outer_radius_spin = radius_spin(
            "No effect at this radius or beyond it (image pixels)."
        )
        self.outer_radius_spin.valueChanged.connect(self.set_outer_radius)
        self.inner_radius_spin = radius_spin(
            "Hard core at the inner target inside this radius (image pixels). "
            "Equal inner/outer radii give a hard edge."
        )
        self.inner_radius_spin.valueChanged.connect(self.set_inner_radius)
        self.feather_label = QLabel()
        self.target_opacity_spin = percent_spin(
            "Inner (hard core) player fog target: 0% clear, 50% dim, 100% black. Remove "
            "fog only reduces toward the target; Add fog only increases toward it."
        )
        self.target_opacity_spin.valueChanged.connect(self.set_target_opacity)
        self.outer_target_spin = percent_spin(
            "Soft band target: between the radii the change follows a smoothstep from none at "
            "the outer radius to this opacity at the inner radius. Overlapping passes do not "
            "build up opacity."
        )
        self.outer_target_spin.valueChanged.connect(self.set_outer_target_opacity)
        self.dm_opacity_spin = percent_spin()
        self.dm_opacity_spin.setValue(50)
        self.dm_opacity_spin.setAccessibleName("DM fog opacity; player fog always opaque")
        self.dm_opacity_spin.valueChanged.connect(session.set_dm_opacity)
        self.brush_fields = {
            "outer": SliderField(self.outer_radius_spin, BRUSH_MIN, BRUSH_MAX),
            "inner": SliderField(self.inner_radius_spin, BRUSH_MIN, BRUSH_MAX),
            "inner_target": SliderField(self.target_opacity_spin, 0, 100),
            "outer_target": SliderField(self.outer_target_spin, 0, 100),
        }
        self.dm_opacity_field = SliderField(self.dm_opacity_spin, 0, 100)
        form = QFormLayout(self)
        form.addRow(self.fog_check)
        form.addRow("Brush outer radius", self.brush_fields["outer"])
        form.addRow("Brush inner radius", self.brush_fields["inner"])
        form.addRow("Feather width", self.feather_label)
        form.addRow("Inner target opacity", self.brush_fields["inner_target"])
        form.addRow("Outer band target opacity", self.brush_fields["outer_target"])
        form.addRow("DM fog opacity only", self.dm_opacity_field)

    def set_outer_radius(self, value: float) -> None:
        self.session.set_brush_radii(min(self.session.brush_inner_radius, value), value)

    def set_inner_radius(self, value: float) -> None:
        self.session.set_brush_radii(value, self.session.brush_outer_radius)

    def set_target_opacity(self, value: int) -> None:
        self.session.set_target_opacity(value, reveal=self.session.tool == "reveal")

    def set_outer_target_opacity(self, value: int) -> None:
        self.session.set_target_opacity(value, reveal=self.session.tool == "reveal", outer=True)

    def sync(self, enabled: bool) -> None:
        session = self.session
        self.setEnabled(enabled)
        self.fog_check.setEnabled(enabled)
        with QSignalBlocker(self.fog_check):
            self.fog_check.setChecked(session.fog_enabled)
        painting = enabled and session.fog_enabled and session.tool != "pan"
        for field in self.brush_fields.values():
            field.setEnabled(painting)
        with QSignalBlocker(self.outer_radius_spin):
            self.outer_radius_spin.setValue(session.brush_outer_radius)
        with QSignalBlocker(self.inner_radius_spin):
            self.inner_radius_spin.setMaximum(session.brush_outer_radius)
            self.inner_radius_spin.setValue(session.brush_inner_radius)
        self.feather_label.setText(
            f"{session.brush_outer_radius - session.brush_inner_radius:.1f} image px"
        )
        reveal = session.tool == "reveal"
        with QSignalBlocker(self.target_opacity_spin):
            self.target_opacity_spin.setValue(
                session.reveal_opacity if reveal else session.hide_opacity
            )
        with QSignalBlocker(self.outer_target_spin):
            self.outer_target_spin.setValue(
                session.reveal_outer_opacity if reveal else session.hide_outer_opacity
            )
        with QSignalBlocker(self.dm_opacity_spin):
            self.dm_opacity_spin.setValue(session.dm_opacity)
        for field in (*self.brush_fields.values(), self.dm_opacity_field):
            field.refresh()
