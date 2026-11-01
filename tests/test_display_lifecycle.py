from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QScreen, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from battlemap_manager.controller import choose_screen, screen_key
from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import DisplayGeometry, Size
from battlemap_manager.session import MapSession
from battlemap_manager.settings import MemoryStore
from battlemap_manager.view import MapCanvas


def fake_screen(name: str, geometry: QRect) -> Mock:
    screen = Mock(spec=QScreen)
    screen.name.return_value = name
    screen.manufacturer.return_value = "Test"
    screen.model.return_value = "Monitor"
    screen.serialNumber.return_value = name
    screen.geometry.return_value = geometry
    return screen


def test_screen_selection_does_not_assume_contiguous_origins() -> None:
    main = fake_screen("Laptop", QRect(0, 0, 1366, 768))
    player = fake_screen("TV", QRect(-1920, -300, 1920, 1080))
    assert choose_screen([main, player], "auto", main) is player
    assert choose_screen([main, player], screen_key(main), main) is main
    assert choose_screen([main, player], "missing", main) is player
    assert choose_screen([main], "auto", main) is None
    assert choose_screen([main, player], "window", main) is None


def test_geometry_change_keeps_custom_cm_and_new_default(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.session.cell(5)
    view = window.session.view
    assert view is not None
    cm = view.cell_px / window.session.geometry.px_per_cm
    target = fake_screen("TV", QRect(2000, 200, 1280, 720))
    window.controller.output_screen = target
    window.controller._geometry_changed()
    assert window.session.view is not None
    assert window.session.view.cell_px / (1280 / 90) == pytest.approx(cm)
    window.session.reset_cell()
    assert window.session.view.cell_px == pytest.approx(1280 / 90 * 2.54)
    window.controller.output_screen = None


def test_replacement_does_not_overwrite_old_pan_with_new_viewport(session: MapSession) -> None:
    from PySide6.QtGui import QPixmap

    pixmap = QPixmap(4000, 3000)
    pixmap.fill(Qt.GlobalColor.red)
    session.prepare(
        "old.png", pixmap, "folder", geometry=DisplayGeometry(1920), viewport=Size(1920, 1080)
    )
    session.pan(1000, 500)
    before = session.view
    assert before is not None
    session.prepare(
        "new.png", pixmap, "folder", geometry=DisplayGeometry(960), viewport=Size(960, 540)
    )
    restored = session.settings.view("folder", "old.png", DisplayGeometry(1920))
    assert restored == before


def test_prepare_ruler_does_not_reset_saved_map_cell(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.session.cell(6)
    view = window.session.view
    assert view is not None
    window.controller.prepare_ruler()
    window.controller.prepare("tavern.png")
    assert window.session.view is not None
    assert window.session.view.cell_px == pytest.approx(view.cell_px)


def test_player_wheel_zoom_is_anchored(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.controller.show()
    player = window.controller.window
    assert player is not None
    scene = window.session
    scene.zoom(8)
    before = scene.view
    assert before is not None
    canvas = player.canvas
    position = QPointF(canvas.width() / 2, canvas.height() / 2)
    event = QWheelEvent(
        position,
        position,
        QPointF().toPoint(),
        QPointF(0, 120).toPoint(),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(canvas, event)
    assert scene.view is not None
    assert scene.view.zoom == pytest.approx(before.zoom * 1.1)
    assert scene.view.cell_px == before.cell_px


def test_full_fog_pixels_and_window_close_resets(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.session.set_fog(True)
    window.controller.show()
    player = window.controller.window
    assert player is not None
    image = player.canvas.grab().toImage()
    assert all(
        image.pixelColor(x, y).name() == "#000000"
        for x in range(0, image.width(), 17)
        for y in range(0, image.height(), 17)
    )
    QTest.keyClick(player, Qt.Key.Key_Escape)
    assert window.session.fog_mask is None and window.session.path is None


def test_failed_library_switch_preserves_scene_and_successful_switch_clears(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    window.controller.prepare("tavern.png")
    window.session.set_fog(True)
    mask = window.session.fog_mask
    assert not window.controller.set_library(tmp_path / "missing")
    assert window.session.path == "tavern.png" and window.session.fog_mask is mask
    folder = tmp_path / "other"
    folder.mkdir()
    assert window.controller.set_library(folder)
    assert window.session.path is None and window.session.fog_mask is None


def test_window_preferences_are_independent_and_reopen(window: MainWindow, maps: Path) -> None:
    store = window.settings.store
    assert isinstance(store, MemoryStore)
    window.settings.set("picture_width_cm", "95")
    window.close()
    reopened = MainWindow(store)
    try:
        assert reopened.controller.library is not None
        assert reopened.controller.library.folder == maps
        assert reopened.settings.width_cm() == 95
        assert reopened.session.path is None and not reopened.session.shared
    finally:
        reopened.close()


def test_windowed_mode_and_output_resize_calibration(window: MainWindow) -> None:
    window.controller.select_screen("window")
    window.controller.prepare("tavern.png")
    window.controller.show()
    player = window.controller.window
    assert player is not None and not player.isFullScreen()
    before = window.session.geometry
    player.resize(650, 450)
    QApplication.processEvents()
    assert window.session.geometry == before
    assert window.session.viewport == Size(player.canvas.width(), player.canvas.height())
    assert isinstance(player.canvas, MapCanvas)


def test_native_window_failure_is_reported_and_blocks_publication(
    window: MainWindow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import battlemap_manager.controller as module

    assert window.controller.prepare("tavern.png")

    def failed(*args: object) -> None:
        raise RuntimeError("injected native window failure")

    monkeypatch.setattr(module, "BattleMapWindow", failed)
    assert not window.controller.show()
    assert window.session.presentation_blocked and not window.session.shared
    assert "native window failure" in window.log.toPlainText()
