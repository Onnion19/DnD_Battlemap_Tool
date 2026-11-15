"""A modal color picker that reports every color while the user is still choosing."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QWidget


class ColorPicker:
    """Opens Qt's own color dialog, because the native Windows one reports only on close.

    ``dialog`` is the open dialog while :meth:`pick` runs and ``None`` otherwise.
    """

    def __init__(self, parent: QWidget) -> None:
        self.parent = parent
        self.dialog: QColorDialog | None = None

    def pick(
        self, title: str, original: QColor, preview: Callable[[QColor], object]
    ) -> QColor | None:
        """Calls ``preview`` with each color picked; returns the choice on OK.

        Cancel shows ``original`` through ``preview`` again and returns ``None``.
        """
        dialog = QColorDialog(original, self.parent)
        dialog.setWindowTitle(title)
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        dialog.currentColorChanged.connect(preview)
        self.dialog = dialog
        try:
            accepted = dialog.exec() == QColorDialog.DialogCode.Accepted
            chosen = dialog.selectedColor()
        finally:
            self.dialog = None
            dialog.deleteLater()
        if accepted and chosen.isValid():
            return chosen
        preview(original)
        return None
