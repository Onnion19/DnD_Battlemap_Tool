from __future__ import annotations

from collections.abc import Callable

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QColorDialog

from battlemap_manager.main_window import MainWindow

ORIGINAL = "#80ffffff"


def run_picker(window: MainWindow, app: QApplication, act: Callable[[QColorDialog], None]) -> None:
    panel = window.grid_panel
    failures: list[BaseException] = []

    def drive() -> None:
        dialog = panel.color_dialog
        if dialog is None or not dialog.isVisible():
            QTimer.singleShot(10, drive)
            return
        try:
            act(dialog)
        except BaseException as exc:  # surfaced after the modal loop ends
            failures.append(exc)
            dialog.reject()

    QTimer.singleShot(0, drive)
    panel.choose_color()
    app.processEvents()
    if failures:
        raise failures[0]


@pytest.fixture
def shown(window: MainWindow, app: QApplication) -> MainWindow:
    window.settings.set("screen", "window")
    assert window.controller.prepare("tavern.png")
    assert window.controller.show()
    assert window.settings.grid_color() == ORIGINAL
    return window


def player_color(window: MainWindow) -> str:
    assert window.controller.window is not None
    return window.controller.window.canvas.grid_color


def test_picker_previews_live_and_cancel_restores(shown: MainWindow, app: QApplication) -> None:
    def act(dialog: QColorDialog) -> None:
        assert not dialog.testOption(QColorDialog.ColorDialogOption.ShowAlphaChannel)
        dialog.setCurrentColor(QColor("#ff0000"))
        # Live preview keeps the grid opacity and is not saved yet.
        assert player_color(shown) == "#80ff0000"
        assert shown.settings.grid_color() == ORIGINAL
        dialog.setCurrentColor(QColor("#00ff00"))
        assert player_color(shown) == "#8000ff00"
        dialog.reject()

    run_picker(shown, app, act)
    assert player_color(shown) == ORIGINAL
    assert shown.settings.grid_color() == ORIGINAL
    assert shown.grid_panel.color_dialog is None


def test_picker_ok_saves_chosen_color(shown: MainWindow, app: QApplication) -> None:
    def act(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#123456"))
        dialog.accept()

    run_picker(shown, app, act)
    assert shown.settings.grid_color() == "#80123456"
    assert player_color(shown) == "#80123456"


def test_picker_without_player_display_saves_on_ok(window: MainWindow, app: QApplication) -> None:
    def act(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#0000ff"))
        dialog.accept()

    run_picker(window, app, act)
    assert window.settings.grid_color() == "#800000ff"


def grid_pixels(window: MainWindow, app: QApplication) -> int:
    assert window.controller.window is not None
    app.processEvents()
    image = window.controller.window.canvas.grab().toImage()
    return sum(
        image.pixelColor(x, y).name() == "#ffffff"
        for y in range(0, image.height(), 3)
        for x in range(image.width())
    )


def test_grid_opacity_slider_saves_and_follows_color(shown: MainWindow, app: QApplication) -> None:
    panel = shown.grid_panel
    field = panel.opacity_field
    assert (field.slider.minimum(), field.slider.maximum()) == (0, 100)
    field.slider.setValue(25)
    assert panel.opacity_spin.value() == 25
    assert QColor(shown.settings.grid_color()).alpha() == round(25 * 255 / 100)
    panel.apply_color(QColor("#ffff0000"))
    shown.sync()
    assert panel.opacity_spin.value() == 100 and field.slider.value() == 100


def test_grid_line_width_is_live_saved_and_thicker(shown: MainWindow, app: QApplication) -> None:
    panel = shown.grid_panel
    shown.session.set_grid(True)
    panel.apply_color(QColor("#ffffffff"))
    assert panel.width_spin.value() == 1.0 and panel.width_field.slider.minimum() == 1
    thin = grid_pixels(shown, app)
    assert thin > 0
    panel.width_field.slider.setValue(4)
    assert panel.width_spin.value() == 4.0
    assert shown.settings.grid_width() == 4.0
    assert shown.controller.window is not None
    assert shown.controller.window.canvas.grid_width == 4.0
    assert grid_pixels(shown, app) > 3 * thin
    panel.width_spin.setValue(2.5)
    assert shown.settings.grid_width() == 2.5
    assert panel.width_field.slider.maximum() == 10


def test_grid_line_width_restored_for_new_player_display(
    window: MainWindow, app: QApplication
) -> None:
    window.grid_panel.width_spin.setValue(3)
    window.settings.set("screen", "window")
    assert window.controller.prepare("tavern.png")
    assert window.controller.show()
    assert window.controller.window is not None
    assert window.controller.window.canvas.grid_width == 3.0
