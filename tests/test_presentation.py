from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import DisplayGeometry, image_origin
from battlemap_manager.session import MapSession
from battlemap_manager.ui.library_panel import ROLE


def pixel(window: MainWindow) -> str:
    player = window.controller.window
    assert player is not None
    image = player.canvas.grab().toImage()
    return image.pixelColor(image.width() // 2, image.height() // 2).name()


def test_prepare_fog_publish_replacement_no_spoilers(window: MainWindow, maps: Path) -> None:
    controller, session = window.controller, window.session
    original = (maps / "tavern.png").read_bytes()
    assert controller.prepare("tavern.png")
    assert not session.shared and not session.fog_enabled and controller.window is None
    session.set_fog(True)
    assert controller.show()
    assert pixel(window) == "#000000"
    session.paint_fog((400, 300), (400, 300), 150, reveal=True)
    assert pixel(window) != "#000000"
    old = session.pixmap
    mask = session.fog_mask
    assert not controller.prepare("missing.png")
    assert session.pixmap is old and session.fog_mask is mask and session.shared
    (maps / "broken.png").write_bytes(b"not an image")
    assert not controller.prepare("broken.png")
    assert controller.prepare("dungeons/crypt.webp")
    assert pixel(window) == "#000000"
    assert not session.shared and not session.fog_enabled
    assert controller.show()
    assert pixel(window) != "#000000"
    controller.close_map()
    assert session.path is None and session.fog_mask is None
    assert (maps / "tavern.png").read_bytes() == original


@pytest.mark.parametrize(
    "ref", ["castle.jpg", "dungeons/castle.jpeg", "CASTLE.JPG", "dungeons/CASTLE.JPEG"]
)
def test_jpeg_discovery_presentation_and_export(window: MainWindow, maps: Path, ref: str) -> None:
    source = maps.joinpath(*ref.split("/"))
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("#377ab5"))
    assert image.save(str(source))
    original = source.read_bytes()
    decoded = QImage(str(source))
    assert not decoded.isNull()

    window.library_panel.refresh()
    items = window.tree.findItems(
        source.name, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
    )
    assert len(items) == 1 and items[0].data(0, ROLE) == ref
    window.tree.setCurrentItem(items[0])
    window.prepare_button.click()
    assert window.session.path == ref
    assert window.session.pixmap is not None
    assert window.session.image.width == 800 and window.session.image.height == 600

    window.session.set_grid(False)
    window.session.set_fog(True)
    assert window.controller.show()
    assert pixel(window) == "#000000"
    window.session.paint_fog((400, 300), (400, 300), 150, reveal=True)
    expected = decoded.pixelColor(400, 300).name()
    assert pixel(window) == expected

    output = maps / "offline-export.png"
    assert window.exporter.export_to(output, include_fog=False)
    exported = QImage(str(output))
    assert (exported.width(), exported.height()) == (800, 600)
    assert exported.pixelColor(400, 300).name() == expected
    assert source.read_bytes() == original


@pytest.mark.parametrize("name", ["broken.jpg", "broken.jpeg"])
def test_corrupt_jpeg_keeps_existing_map(window: MainWindow, maps: Path, name: str) -> None:
    assert window.controller.prepare("tavern.png")
    window.session.set_fog(True)
    assert window.controller.show()
    pixmap, mask = window.session.pixmap, window.session.fog_mask
    (maps / name).write_bytes(b"not an image")

    assert not window.controller.prepare(name)
    assert window.session.path == "tavern.png" and window.session.shared
    assert window.session.pixmap is pixmap and window.session.fog_mask is mask
    assert "Image could not be read" in window.log.toPlainText()


def test_brush_connected_hide_opacity_and_toggle(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    scene = window.session
    scene.set_fog(True)
    scene.paint_fog((100, 300), (700, 300), 60, reveal=True)
    mask = scene.fog_mask
    assert mask is not None
    assert all(mask.pixelColor(x, 300).alpha() == 0 for x in range(100, 701))
    scene.paint_fog((400, 300), (400, 300), 40, reveal=False)
    assert mask.pixelColor(400, 300).alpha() == 255
    window.controller.show()
    for opacity in (0, 50, 100):
        scene.set_dm_opacity(opacity)
        assert pixel(window) == "#000000"
    scene.set_fog(False)
    assert pixel(window) != "#000000"
    scene.set_fog(True)
    assert scene.fog_mask is not None
    assert scene.fog_mask.pixelColor(100, 300).alpha() == 255


def test_preview_mouse_paints_without_pan_and_clips(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    scene, preview = window.session, window.preview
    scene.set_fog(True)
    scene.brush_diameter = 60
    preview.setParent(None)
    preview.resize(800, 800)
    preview.show()
    QApplication.processEvents()
    before = scene.view
    QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=QPoint(100, 400))
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(700, 400),
        QPointF(preview.mapToGlobal(QPoint(700, 400))),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(preview, move)
    QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=QPoint(700, 400))
    assert scene.view == before and scene.fog_mask is not None
    assert scene.fog_mask.pixelColor(400, 300).alpha() == 0
    scene.set_fog(False)
    scene.set_fog(True)
    QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=QPoint(100, 10))
    QApplication.sendEvent(preview, move)
    QTest.mouseRelease(preview, Qt.MouseButton.LeftButton)
    assert scene.fog_mask.pixelColor(400, 300).alpha() == 255
    preview.close()
    preview.setParent(window)


def test_mask_registration_under_transforms(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    scene = window.session
    scene.set_grid(False)
    scene.set_fog(True)
    scene.paint_fog((400, 300), (400, 300), 80, reveal=True)
    window.controller.show()
    player = window.controller.window
    assert player is not None
    operations: tuple[Callable[[], None], ...] = (
        lambda: scene.zoom(3),
        lambda: scene.pan(30, -20),
        lambda: player.resize(700, 450),
        scene.fit,
        scene.toggle_grid,
    )
    for operation in operations:
        operation()
        QApplication.processEvents()
        view = scene.view
        assert view is not None
        ox, oy = image_origin(view, scene.viewport)
        x, y = round(ox + 400 * view.zoom), round(oy + 300 * view.zoom)
        image = player.canvas.grab().toImage()
        ratio = image.devicePixelRatio()
        assert image.pixelColor(round(x * ratio), round(y * ratio)).name() != "#000000"
        assert image.pixelColor(10, 10).name() == "#000000"


def test_shortcut_panel_sync_save_restore(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    scene = window.session
    window.controller.show()
    player = window.controller.window
    assert player is not None
    QTest.keyClick(player, Qt.Key.Key_G)
    assert scene.view is not None and not scene.view.grid
    assert not window.grid_check.isChecked() and not window.grid_action.isChecked()
    window.grid_check.setChecked(True)
    assert scene.view.grid and window.grid_action.isChecked()
    QTest.keyClick(player, Qt.Key.Key_BracketRight)
    QTest.keyClick(player, Qt.Key.Key_Plus)
    scene.save()
    saved = scene.view
    QTest.keyClick(player, Qt.Key.Key_Escape)
    assert window.controller.window is None and scene.path is None
    window.controller.prepare("tavern.png")
    assert scene.view is not None
    assert scene.view.cell_px == pytest.approx(saved.cell_px)
    assert scene.view.zoom == saved.zoom


def test_disconnect_keeps_scene_but_requires_explicit_show(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.session.set_fog(True)
    window.controller.show()
    scene = window.session
    mask = scene.fog_mask
    controller = window.controller
    controller._screen_removed(window.screen())
    player = controller.window
    assert player is not None and not player.isVisible()
    assert not scene.shared and scene.path == "tavern.png" and scene.fog_mask is mask
    assert pixel(window) == "#000000"
    controller._screen_added(window.screen())
    assert not scene.shared and not player.isVisible()
    assert controller.show()
    assert scene.shared and pixel(window) == "#000000"


def test_ruler_is_private_and_not_saved_as_map(window: MainWindow) -> None:
    window.controller.prepare_ruler()
    assert not window.session.shared and window.controller.window is None
    assert window.controller.show()
    player = window.controller.window
    assert player is not None and player.canvas.ruler
    assert not window.fog_check.isEnabled()
    assert not window.grid_check.isEnabled()
    window.controller.close_map()


def test_show_ruler_publishes_on_selected_screen(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.controller.prepare("tavern.png")
    window.controller.show()
    old = window.controller.window
    assert old is not None
    target = window.screen()
    monkeypatch.setattr(window.controller, "target", lambda: target)
    assert window.controller.show_ruler()
    player = window.controller.window
    assert player is not None and player.isVisible() and player.canvas.ruler
    assert window.session.shared and window.controller.output_screen is target
    assert window.session.path == "Calibration ruler (25.4 cm)"
    window.controller.close_map()


@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 2])
def test_session_calibration_restores_physical_cells(session: MapSession, ratio: float) -> None:
    pixmap = QPixmap(4000, 3000)
    pixmap.fill(Qt.GlobalColor.red)
    session.calibrate(DisplayGeometry(1920))
    session.prepare("map.png", pixmap, "folder")
    session.cell(3)
    assert session.view is not None
    cell = session.view.cell_px
    session.calibrate(DisplayGeometry(1920 / ratio))
    assert session.view.cell_px * ratio == pytest.approx(cell)
    session.clear()
    session.prepare("map.png", pixmap, "folder")
    assert session.view is not None
    assert session.view.cell_px * ratio == pytest.approx(cell)


@pytest.mark.parametrize("diameter", [0, -1, float("nan"), float("inf")])
def test_invalid_brush_reports_exception(session: MapSession, diameter: float) -> None:
    with pytest.raises(ValueError):
        session.paint_fog((0, 0), (1, 1), diameter, reveal=True)


def test_allocation_and_paint_failure_fail_closed(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    import battlemap_manager.session as module

    window.controller.prepare("tavern.png")
    window.controller.show()

    def failed(*args: object) -> QImage:
        raise MemoryError("injected allocation failure")

    with monkeypatch.context() as patch:
        patch.setattr(module, "new_fog_mask", failed)
        window.session.set_fog(True)
        assert window.session.presentation_blocked and pixel(window) == "#000000"
        assert not window.session.publish()
        assert "allocation" in window.log.toPlainText()
    window.session.set_fog(True)
    assert not window.session.presentation_blocked
    assert window.controller.show()
    assert pixel(window) == "#000000"


def test_bound_notice_and_debounced_save(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    scene = window.session
    scene.calibrate(DisplayGeometry(100, 1000), reset=True)
    assert "bounded" in window.log.toPlainText()
    assert scene.view is not None and scene.view.cell_px == 8
    scene.calibrate(DisplayGeometry(1920, 90), reset=True)
    scene.zoom(1)
    assert scene._timer.isActive()
    QTest.qWait(600)
    assert not scene._timer.isActive()


def test_library_selection_alone_does_not_replace(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.filter_edit.setText("crypt")
    assert window.tree.topLevelItemCount() == 1
    folder = window.tree.topLevelItem(0)
    assert folder is not None
    item = folder.child(0)
    assert item is not None
    window.tree.setCurrentItem(item)
    assert window.session.path == "tavern.png"
    window.prepare_button.click()
    assert window.session.path == "dungeons/crypt.webp"
