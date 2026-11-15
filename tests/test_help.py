from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from battlemap_manager.main_window import HELP_TEXT, MainWindow
from battlemap_manager.ui.help_dialog import HelpDialog, fitted_size


@dataclass
class Seen:
    """What the help window looked like while it was open."""

    opened: bool = False
    text: str = ""
    height: int = 0
    room: int = 0
    scrolls: bool = False


def while_open(open_help: Callable[[], object]) -> Seen:
    """Runs a call that opens the modal help and closes it again from inside its event loop."""
    seen = Seen()

    def inspect() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, HelpDialog):
            seen.opened = True
            seen.text = modal.body.toPlainText()
            seen.height = modal.height()
            seen.room = modal.screen().availableGeometry().height()
            seen.scrolls = modal.body.verticalScrollBar().maximum() > 0
        if modal is not None:
            modal.close()

    QTimer.singleShot(0, inspect)
    open_help()
    return seen


def test_the_help_menu_opens_the_whole_guide(window: MainWindow) -> None:
    guide = next(a for a in window.help_menu.actions() if a.text() == "Usage and calibration")
    seen = while_open(guide.trigger)
    assert seen.opened
    assert seen.text == HELP_TEXT


def test_the_guide_scrolls_instead_of_outgrowing_the_screen(window: MainWindow) -> None:
    seen = while_open(window.show_help)
    assert seen.opened
    assert 0 < seen.height <= seen.room
    assert seen.scrolls, "the guide is longer than the window, so it must scroll"


def test_the_window_is_sized_to_the_screen_it_opens_on(window: MainWindow) -> None:
    assert fitted_size(QSize(2560, 1392)) == QSize(560, 640)
    assert fitted_size(QSize(1536, 816)) == QSize(560, 640)
    assert fitted_size(QSize(1280, 672)) == QSize(560, 592), "a 1080p laptop at 150% scaling"
    assert fitted_size(QSize(400, 300)) == QSize(320, 220)
    dialog = HelpDialog(HELP_TEXT, window)
    assert dialog.size() == fitted_size(dialog.screen().availableGeometry().size())


def test_the_guide_closes_with_its_button_and_with_escape(window: MainWindow) -> None:
    dialog = HelpDialog(HELP_TEXT, window)
    assert dialog.body.isReadOnly()
    dialog.show()
    close = dialog.buttons.button(QDialogButtonBox.StandardButton.Close)
    assert close is not None
    QTest.mouseClick(close, Qt.MouseButton.LeftButton)
    assert not dialog.isVisible()
    dialog.show()
    QTest.keyClick(dialog.body, Qt.Key.Key_Escape)
    assert not dialog.isVisible()
