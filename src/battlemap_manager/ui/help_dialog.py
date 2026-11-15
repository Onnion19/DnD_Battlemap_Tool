"""A read-only guide that scrolls, so it never outgrows a small laptop screen."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout, QWidget

WIDTH = 560
MAX_HEIGHT = 640
SCREEN_MARGIN = 80


def fitted_size(room: QSize) -> QSize:
    """The window size for a screen area: roomy, but always inside it."""
    return QSize(
        min(WIDTH, room.width() - SCREEN_MARGIN),
        min(MAX_HEIGHT, room.height() - SCREEN_MARGIN),
    )


class HelpDialog(QDialog):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Battlemap Manager")
        self.body = QPlainTextEdit(text)
        self.body.setReadOnly(True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.body)
        layout.addWidget(self.buttons)
        self.resize(fitted_size(self.screen().availableGeometry().size()))
