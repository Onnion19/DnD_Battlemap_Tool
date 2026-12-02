"""Right-hand column: status, Show/Close buttons, tool bar and private preview."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget

from ..controller import Controller
from .toolbar import ToolBar


class PresentationPanel(QWidget):
    def __init__(self, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.session = controller.session
        self.preview = controller.preview
        self.preview.setAccessibleName("Private DM map preview")
        self.map_label = QLabel("No map prepared.")
        self.map_label.setWordWrap(True)
        self.show_button = QPushButton("Show on player display")
        self.show_button.clicked.connect(controller.show)
        self.close_button = QPushButton("Close map / discard fog")
        self.close_button.clicked.connect(controller.close_map)
        self.tool_bar = ToolBar(self.session)
        self.upright_check = QCheckBox("Keep DM preview upright")
        self.upright_check.setAccessibleName("Keep DM preview upright")
        self.upright_check.setToolTip(
            "Checked: keep the DM map in its original orientation; the yellow outline "
            "tracks the player view. Unchecked: rotate the preview with the players. "
            "This preference is remembered and never changes the player scene."
        )
        self.upright_check.setChecked(self.session.dm_preview_upright)
        self.upright_check.toggled.connect(self._set_preview_mode)
        layout = QVBoxLayout(self)
        layout.addWidget(self.map_label)
        layout.addWidget(self.show_button)
        layout.addWidget(self.tool_bar)
        layout.addWidget(self.upright_check)
        layout.addWidget(self.preview, 1)
        layout.addWidget(
            QLabel("Preview: right-drag always pans; left button uses the selected tool.")
        )
        layout.addWidget(self.close_button)

    def _set_preview_mode(self, upright: bool) -> None:
        self.session.set_dm_preview_upright(upright)
        with QSignalBlocker(self.upright_check):
            self.upright_check.setChecked(self.session.dm_preview_upright)

    def sync(self, ready: bool, ruler: bool) -> None:
        session = self.session
        with QSignalBlocker(self.upright_check):
            self.upright_check.setChecked(session.dm_preview_upright)
        self.show_button.setEnabled(ready and not session.presentation_blocked)
        self.close_button.setEnabled(ready)
        self.tool_bar.sync(ready and not ruler)
        state = (
            "BLOCKED - output black"
            if session.presentation_blocked
            else "SHARED"
            if session.shared
            else "PRIVATE"
        )
        self.map_label.setText(f"{state}: {session.path}" if ready else "No map prepared.")
