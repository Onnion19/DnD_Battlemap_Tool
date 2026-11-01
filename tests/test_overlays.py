from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter, QPixmap

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import DisplayGeometry, MapView, Size
from battlemap_manager.overlays import Audience, Overlay, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.view import paint_scene


@dataclass(frozen=True)
class Mark:
    rectangle: tuple[float, float, float, float] = (20, 20, 40, 40)
    color: str = "#00ff00"

    def bounds(self) -> QRectF:
        return QRectF(*self.rectangle)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        painter.fillRect(self.bounds(), QColor(self.color))


@dataclass(frozen=True)
class Label:
    def bounds(self) -> QRectF:
        return QRectF(100, 100, 200, 80)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(self.bounds(), Qt.AlignmentFlag.AlignCenter, "Custom type")


def setup(session: MapSession) -> None:
    pixmap = QPixmap(400, 300)
    pixmap.fill(Qt.GlobalColor.red)
    session.prepare("map.png", pixmap, "folder")
    session.set_viewport(Size(400, 300))
    session.set_grid(False)
    assert session.publish()


DEFAULT_SIZE = Size(400, 300)


def render(
    session: MapSession,
    audience: Audience = Audience.PLAYERS,
    size: Size = DEFAULT_SIZE,
    ratio: float = 1,
) -> QImage:
    image = QImage(
        round(size.width * ratio),
        round(size.height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    painter = QPainter(image)
    try:
        paint_scene(painter, session, size, "#ffffffff", audience, ratio)
    finally:
        painter.end()
    return image


@pytest.mark.parametrize("space", list(Space))
@pytest.mark.parametrize("audience", list(Audience))
def test_coordinate_roundtrips(space: Space, audience: Audience) -> None:
    context = RenderContext(
        Size(4000, 3000),
        Size(800, 600),
        Size(1920, 1080),
        MapView(2, 54.1867, 1500, 1200),
        DisplayGeometry(1920),
        audience,
    )
    point = QPointF(3, 7)
    assert context.from_target(space, context.to_target(space, point)) == point
    if space is Space.GRID:
        distance = context.to_target(space, QPointF(1, 0)).x() - (
            context.to_target(space, QPointF(0, 0)).x()
        )
        expected = 54.1867 if audience is Audience.PLAYERS else 0.2 * 54.1867 / 2
        assert distance == pytest.approx(expected)
    elif space is Space.VIEWPORT:
        assert context.to_target(space, point) == point


@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 2])
def test_grid_physical_radius_independent_of_zoom(ratio: float) -> None:
    view = MapView(1, 54.1867 / ratio, 2000, 1500, False)
    context = RenderContext(
        Size(4000, 3000),
        Size(1920 / ratio, 1080 / ratio),
        Size(1920 / ratio, 1080 / ratio),
        view,
        DisplayGeometry(1920 / ratio),
        Audience.PLAYERS,
        ratio,
    )
    for zoom in (0.5, 1, 4):
        candidate = replace(context, view=replace(view, zoom=zoom))
        transform = candidate.transform(Space.GRID)
        assert transform.m11() * ratio == pytest.approx(54.1867)


def test_extensible_ordering_updates_and_empty_parity(session: MapSession) -> None:
    setup(session)
    before = render(session)
    assert render(session) == before
    session.add_overlay(Overlay("mark", Mark(), order=2))
    session.add_overlay(Overlay("below", Mark(color="#0000ff"), order=1))
    session.add_overlay(Overlay("label", Label()))
    assert render(session).pixelColor(30, 30).name() == "#00ff00"
    session.update_overlay(Overlay("mark", Mark(color="#ffffff"), order=2))
    assert render(session).pixelColor(30, 30).name() == "#ffffff"
    session.remove_overlay("mark")
    assert render(session).pixelColor(30, 30).name() == "#0000ff"
    session.remove_overlay("below")
    session.remove_overlay("label")
    assert render(session) == before
    with pytest.raises(KeyError):
        session.remove_overlay("missing")
    with pytest.raises(KeyError):
        session.update_overlay(Overlay("missing", Mark()))
    session.add_overlay(Overlay("same", Mark()))
    with pytest.raises(ValueError):
        session.add_overlay(Overlay("same", Mark()))


def test_dm_only_not_invoked_on_players(session: MapSession) -> None:
    setup(session)
    calls: list[Audience] = []

    class Private:
        def bounds(self) -> QRectF:
            calls.append(Audience.DM)
            return QRectF(20, 20, 40, 40)

        def draw(self, painter: QPainter, context: RenderContext) -> None:
            assert context.audience is Audience.DM
            painter.fillRect(self.bounds(), Qt.GlobalColor.green)

    session.add_overlay(Overlay("private", Private(), audience=Audience.DM))
    assert render(session).pixelColor(30, 30).name() == "#ff0000"
    assert not calls
    assert render(session, Audience.DM).pixelColor(30, 30).name() == "#00ff00"
    assert calls
    session.blackout()
    assert render(session).pixelColor(30, 30).name() == "#000000"


@pytest.mark.parametrize("space", list(Space))
def test_overlays_obey_fog_and_external_clip(session: MapSession, space: Space) -> None:
    setup(session)

    class Unclipped:
        def bounds(self) -> QRectF:
            return QRectF(-10000, -10000, 20000, 20000)

        def draw(self, painter: QPainter, context: RenderContext) -> None:
            painter.setClipping(False)
            painter.resetTransform()
            painter.fillRect(QRectF(0, 0, 800, 800), Qt.GlobalColor.green)
            painter.setOpacity(0)

    session.add_overlay(Overlay("unclipped", Unclipped(), space=space))
    session.set_viewport(Size(800, 800))
    shot = render(session, size=Size(800, 800))
    assert shot.pixelColor(400, 400).name() == "#00ff00"
    assert shot.pixelColor(10, 10).name() == "#000000"
    session.set_fog(True)
    shot = render(session, size=Size(800, 800))
    assert shot.pixelColor(400, 400).name() == "#000000"
    session.paint_fog((200, 150), (200, 150), 100, reveal=True)
    assert render(session, size=Size(800, 800)).pixelColor(400, 400).name() == "#00ff00"


def test_state_isolation_between_drawables(session: MapSession) -> None:
    setup(session)

    class Mutator:
        def bounds(self) -> QRectF:
            return QRectF(0, 0, 400, 300)

        def draw(self, painter: QPainter, context: RenderContext) -> None:
            painter.setOpacity(0)
            painter.translate(10000, 10000)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)

    session.add_overlay(Overlay("mutator", Mutator()))
    session.add_overlay(Overlay("mark", Mark()))
    assert render(session).pixelColor(30, 30).name() == "#00ff00"


def test_custom_text_drawable_produces_visible_glyphs(session: MapSession) -> None:
    font = Path(os.environ["SYSTEMROOT"]) / "Fonts" / "segoeui.ttf"
    font_id = QFontDatabase.addApplicationFont(str(font))
    assert font_id >= 0
    try:
        setup(session)
        session.add_overlay(Overlay("custom-text", Label()))
        image = render(session)
        white = sum(
            image.pixelColor(x, y).red() > 200
            and image.pixelColor(x, y).green() > 200
            and image.pixelColor(x, y).blue() > 200
            for x in range(100, 300)
            for y in range(100, 180)
        )
        assert white > 10
    finally:
        QFontDatabase.removeApplicationFont(font_id)


def test_failure_blocks_and_clears_on_replacement(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.controller.show()

    class Broken:
        def bounds(self) -> QRectF:
            return QRectF(0, 0, 800, 600)

        def draw(self, painter: QPainter, context: RenderContext) -> None:
            raise RuntimeError("injected rendering failure")

    window.session.add_overlay(Overlay("broken-drawable", Broken()))
    shot = render(window.session)
    assert shot.pixelColor(200, 150).name() == "#000000"
    assert window.session.presentation_blocked and not window.session.shared
    assert "broken-drawable" in window.log.toPlainText()
    assert not window.controller.show()
    assert window.controller.prepare("dungeons/crypt.webp")
    assert not window.session.overlays and not window.session.presentation_blocked


def test_overlay_redraw_and_lifecycle(session: MapSession) -> None:
    setup(session)
    changed: list[bool] = []
    session.changed.connect(lambda: changed.append(True))
    session.add_overlay(Overlay("a", Mark()))
    session.update_overlay(Overlay("a", Mark(), visible=False))
    session.remove_overlay("a")
    assert len(changed) == 3
    session.add_overlay(Overlay("a", Mark()))
    session.blackout()
    assert session.overlays
    session.clear()
    assert not session.overlays
    with pytest.raises(ValueError):
        session.add_overlay(Overlay("no-map", Mark()))


def test_grid_space_follows_grid_offset_for_players_and_dm() -> None:
    view = MapView(2.0, 40.0, 100, 100, True, 0.5, 0.25)
    image, viewport = Size(400, 300), Size(800, 600)
    players = RenderContext(
        image, viewport, viewport, view, DisplayGeometry(1920), Audience.PLAYERS
    )
    origin = players.to_target(Space.GRID, QPointF(0, 0))
    map_origin = players.to_target(Space.MAP, QPointF(0, 0))
    assert origin.x() - map_origin.x() == pytest.approx(20)
    assert origin.y() - map_origin.y() == pytest.approx(10)
    preview = Size(400, 300)
    dm = RenderContext(image, preview, viewport, view, DisplayGeometry(1920), Audience.DM)
    dm_origin = dm.to_target(Space.GRID, QPointF(0, 0))
    dm_map = dm.to_target(Space.MAP, QPointF(0, 0))
    cell = dm.to_target(Space.GRID, QPointF(1, 0)).x() - dm_origin.x()
    assert dm_origin.x() - dm_map.x() == pytest.approx(0.5 * cell)
    assert dm_origin.y() - dm_map.y() == pytest.approx(0.25 * cell)
