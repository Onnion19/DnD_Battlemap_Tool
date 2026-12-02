from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from shape_support import CELL_GEOMETRY, Emissions, place

from battlemap_manager import model as bm
from battlemap_manager.export import export_size, render_map_export, save_png
from battlemap_manager.main_window import MainWindow
from battlemap_manager.overlays import Audience, Overlay, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import ShapeStyle
from battlemap_manager.ui.export_dialog import EXPORT_FOLDER, ExportDialog

WHITE = "#ffffffff"


def prepare_scene(session: MapSession) -> None:
    """A 400 x 300 red map with a green patch, shown at 1:1 with 40 px cells offset 10/20."""
    pixmap = QPixmap(400, 300)
    pixmap.fill(QColor("#c03030"))
    painter = QPainter(pixmap)
    painter.fillRect(QRectF(90, 70, 20, 20), QColor("#00ff00"))
    painter.end()
    session.prepare("map.png", pixmap, "folder", geometry=CELL_GEOMETRY, viewport=bm.Size(400, 300))
    session.set_grid(False)
    session.set_grid_offset(10, 20)


def turned(x: int, y: int, turns: int) -> tuple[int, int]:
    """Where original pixel (x, y) of the 400 x 300 map lands after clockwise quarter turns."""
    w, h = 400, 300
    return ((x, y), (h - 1 - y, x), (w - 1 - x, h - 1 - y), (y, w - 1 - x))[turns]


@pytest.mark.parametrize("turns", range(4))
def test_export_is_the_whole_map_at_original_resolution(session: MapSession, turns: int) -> None:
    prepare_scene(session)
    assert session.publish()
    session.shapes.set_style(ShapeStyle(border_px=0, fill_color="#00ffff", fill_opacity=100))
    # Grid cells (6, 4)-(8, 5) cover image pixels 250..330 x 180..220.
    place(session, "rectangle", (6, 4), (8, 5))
    session.set_fog(True)
    session.paint_fog((100, 80), (100, 80), 36, reveal=True)
    session.paint_fog((290, 200), (290, 200), 36, reveal=True)
    session.rotate(turns)
    changes = Emissions(session.changed)
    view, mask = session.view, session.fog_mask
    assert mask is not None
    mask_copy, shapes = mask.copy(), session.shapes.shapes

    fogged = render_map_export(session, WHITE, 1, include_fog=True)
    clear = render_map_export(session, WHITE, 1, include_fog=False)

    size = (300, 400) if turns % 2 else (400, 300)
    assert (fogged.width(), fogged.height()) == size == export_size(session)
    for image in (fogged, clear):
        assert image.pixelColor(*turned(100, 80, turns)).name() == "#00ff00"
        assert image.pixelColor(*turned(290, 200, turns)).name() == "#00ffff"
        assert image.pixelColor(*turned(0, 0, turns)).name() in ("#000000", "#c03030")
    assert fogged.pixelColor(*turned(200, 150, turns)).name() == "#000000"
    assert fogged.pixelColor(*turned(0, 0, turns)).name() == "#000000"
    assert clear.pixelColor(*turned(200, 150, turns)).name() == "#c03030"
    assert clear.pixelColor(*turned(0, 0, turns)).name() == "#c03030"
    assert changes.count == 0 and session.view is view and session.shared
    assert session.fog_mask is mask and mask == mask_copy and session.shapes.shapes == shapes


def test_export_ignores_pan_and_keeps_grid_proportions(session: MapSession) -> None:
    prepare_scene(session)
    session.set_grid(True)
    session.zoom_at(2, 200, 150)
    assert session.view is not None and session.view.zoom == 2
    first = render_map_export(session, WHITE, 4, include_fog=False)
    session.pan(37, -21)
    assert render_map_export(session, WHITE, 4, include_fog=False) == first
    # A cell is 40 / 2 = 20 image pixels from (5, 10); a 4 px line is 2 image pixels.
    row = [first.pixelColor(x, 13).name() for x in range(20, 40)]
    assert row.count("#ffffff") == 2 and row[4:6] == ["#ffffff", "#ffffff"]
    assert first.dotsPerMeterX() == first.dotsPerMeterY() == round(20 / 0.0254)
    session.set_grid(False)
    hidden = render_map_export(session, WHITE, 4, include_fog=False)
    assert hidden.pixelColor(25, 13).name() == "#c03030"


class Paint:
    def bounds(self) -> QRectF:
        return QRectF(0, 0, 400, 300)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        painter.fillRect(self.bounds(), QColor("#ff00ff"))


def test_export_leaves_out_dm_only_overlays(session: MapSession) -> None:
    prepare_scene(session)
    session.add_overlay(Overlay("dm-note", Paint(), Space.MAP, Audience.DM))
    image = render_map_export(session, WHITE, 1, include_fog=False)
    assert image.pixelColor(200, 150).name() == "#c03030"
    session.update_overlay(Overlay("dm-note", Paint(), Space.MAP, Audience.PLAYERS))
    image = render_map_export(session, WHITE, 1, include_fog=False)
    assert image.pixelColor(200, 150).name() == "#ff00ff"


def test_export_refuses_unprepared_or_blocked_scenes(session: MapSession) -> None:
    with pytest.raises(ValueError, match="Prepare a map"):
        render_map_export(session, WHITE, 1, include_fog=True)
    prepare_scene(session)
    session.presentation_blocked = True
    with pytest.raises(ValueError, match="blocked"):
        render_map_export(session, WHITE, 1, include_fog=True)


def test_save_png_writes_atomically_and_protects_the_source(tmp_path: Path) -> None:
    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(QColor("#123456"))
    image.setDotsPerMeterX(1575)
    image.setDotsPerMeterY(1575)
    source = tmp_path / "map.png"
    source.write_bytes(b"original")
    target = tmp_path / "out.png"
    save_png(image, target, source)
    loaded = QImage(str(target))
    assert loaded.size() == image.size() and loaded.pixelColor(1, 1).name() == "#123456"
    assert loaded.dotsPerMeterX() == 1575
    with pytest.raises(ValueError, match="never overwritten"):
        save_png(image, tmp_path / "MAP.png", source)
    assert source.read_bytes() == b"original"
    with pytest.raises(ValueError, match=r"\.png"):
        save_png(image, tmp_path / "out.jpg")
    missing = tmp_path / "missing" / "out.png"
    with pytest.raises(OSError):
        save_png(image, missing)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["map.png", "out.png"]


def test_export_dialog_offers_fog_only_when_enabled() -> None:
    dialog = ExportDialog((1200, 800), True)
    assert dialog.include_fog and dialog.fog_check.isEnabled()
    dialog.fog_check.setChecked(False)
    assert not dialog.include_fog
    dialog.deleteLater()
    dialog = ExportDialog((1200, 800), False)
    assert not dialog.include_fog and not dialog.fog_check.isEnabled()
    dialog.deleteLater()


def test_menu_export_flow(
    window: MainWindow, maps: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    exporter, action = window.exporter, window.export_action
    assert not action.isEnabled()
    assert window.controller.prepare("dungeons/crypt.webp")
    assert action.isEnabled()
    assert exporter.default_path() == maps / "dungeons" / "crypt-export.png"
    out = tmp_path_factory.mktemp("exports") / "crypt.png"
    answers: dict[str, object] = {"fog": True, "path": out}
    exporter.ask_options = lambda: answers["fog"]  # type: ignore[assignment,return-value]
    exporter.ask_path = lambda: answers["path"]  # type: ignore[assignment,return-value]
    window.session.rotate(1)
    action.trigger()
    exported = QImage(str(out))
    assert (exported.width(), exported.height()) == (600, 800)
    assert "Exported 600 x 800 map without fog" in window.log.toPlainText()
    assert window.settings.text(EXPORT_FOLDER) == str(out.parent)
    assert exporter.default_path() == out.parent / "crypt-export.png"

    source = maps / "dungeons" / "crypt.webp"
    before = source.read_bytes()
    answers["path"] = source.with_suffix(".png")
    source.with_suffix(".png").write_bytes(b"other")
    assert exporter.run()
    answers["path"] = source
    assert not exporter.export_to(source.with_name("crypt.webp"), include_fog=False)
    assert source.read_bytes() == before

    answers["fog"] = None
    out.unlink()
    assert not exporter.run() and not out.exists()

    window.controller.prepare_ruler()
    assert not action.isEnabled() and not exporter.run()
