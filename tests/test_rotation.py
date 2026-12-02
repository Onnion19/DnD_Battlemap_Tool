from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from shape_support import CELL_GEOMETRY, place, render

from battlemap_manager import model as bm
from battlemap_manager.main_window import MainWindow
from battlemap_manager.overlays import Audience, RenderContext, Space, transform_scale
from battlemap_manager.session import MapSession
from battlemap_manager.settings import MemoryStore, Settings
from battlemap_manager.shapes import CircleShape, RectangleShape, ShapeStyle
from battlemap_manager.view import context_for


@pytest.mark.parametrize(
    "turns,expected", [(0, (410, 320)), (1, (380, 310)), (2, (390, 280)), (3, (420, 290))]
)
def test_quarter_turns_project_known_landmark(turns: int, expected: tuple[int, int]) -> None:
    viewport = bm.Size(800, 600)
    view = bm.MapView(1, 50, 2000, 1500, quarter_turns=turns)
    assert bm.map_to_view(view, viewport, 2010, 1520) == expected
    assert bm.view_to_map(view, viewport, *expected) == (2010, 1520)
    anchor = (300, 240)
    point = bm.view_to_map(view, viewport, *anchor)
    zoomed = bm.zoom_at(view, 1.5, anchor, bm.Size(4000, 3000), viewport)
    assert bm.map_to_view(zoomed, viewport, *point) == pytest.approx(anchor)
    moved = bm.pan(view, 17, -9, bm.Size(4000, 3000), viewport)
    before = bm.map_to_view(view, viewport, 2010, 1520)
    after = bm.map_to_view(moved, viewport, 2010, 1520)
    assert (after[0] - before[0], after[1] - before[1]) == pytest.approx((17, -9))


def test_rotation_preserves_scale_and_clamps_in_swapped_axes() -> None:
    image, viewport = bm.Size(1200, 800), bm.Size(600, 400)
    view = bm.MapView(1, 50, 300, 200, grid_offset_x=0.2, grid_offset_y=0.5)
    turned = bm.rotate(view, 1, image, viewport)
    assert turned == replace(view, center_y=300, quarter_turns=1)
    assert bm.visible_rect(turned, image, viewport) == (100, 0, 500, 600)
    assert bm.fit(turned, image, viewport).zoom == pytest.approx(1 / 3)
    centered = replace(view, center_x=600, center_y=400)
    candidate = centered
    for _ in range(4):
        candidate = bm.rotate(candidate, 1, image, viewport)
    assert candidate == centered
    assert bm.rotate(bm.rotate(centered, -1, image, viewport), 1, image, viewport) == centered
    with pytest.raises(ValueError, match="integer"):
        bm.rotate(view, 0.5, image, viewport)  # type: ignore[arg-type]


def test_rotated_grid_phase_and_image_bounds() -> None:
    view = bm.MapView(1, 50, 200, 150, grid_offset_x=0.2, grid_offset_y=0.5, quarter_turns=1)
    lines = bm.grid_lines(view, bm.Size(400, 300), bm.Size(600, 400))
    assert lines.bounds == (150, 0, 450, 400)
    assert lines.xs == (175, 225, 275, 325, 375, 425)
    assert lines.ys == (10, 60, 110, 160, 210, 260, 310, 360)


@pytest.mark.parametrize("turns", range(4))
@pytest.mark.parametrize("upright", [True, False])
@pytest.mark.parametrize("audience", list(Audience))
def test_projection_and_inverse_share_orientation(
    turns: int, upright: bool, audience: Audience
) -> None:
    view = bm.MapView(2, 50, 2000, 1500, grid_offset_x=0.2, grid_offset_y=0.5, quarter_turns=turns)
    context = RenderContext(
        bm.Size(4000, 3000),
        bm.Size(800, 600),
        bm.Size(1920, 1080),
        view,
        bm.DisplayGeometry(1920),
        audience,
        dm_preview_upright=upright,
    )
    for space in Space:
        point = QPointF(3.25, 7.5)
        assert context.from_target(space, context.to_target(space, point)).x() == pytest.approx(
            point.x()
        )
        assert context.from_target(space, context.to_target(space, point)).y() == pytest.approx(
            point.y()
        )
    grid_scale = transform_scale(context.transform(Space.GRID))
    if audience is Audience.PLAYERS:
        assert grid_scale == 50
    else:
        extent = bm.oriented_size(context.image, 0 if upright else turns)
        fitted = min(800 / extent.width, 600 / extent.height)
        assert grid_scale == pytest.approx(fitted * 25)
    if audience is Audience.DM and upright:
        assert context.to_target(Space.MAP, QPointF(0, 0)) == QPointF(0, 0)
    grid_point = QPointF(2, 3)
    source = QPointF((2 + 0.2) * 25, (3 + 0.5) * 25)
    a = context.to_target(Space.GRID, grid_point)
    b = context.to_target(Space.MAP, source)
    assert a.x() == pytest.approx(b.x())
    assert a.y() == pytest.approx(b.y())


def prepare_scene(session: MapSession) -> None:
    pixmap = QPixmap(400, 300)
    pixmap.fill(QColor("#c03030"))
    painter = QPainter(pixmap)
    painter.fillRect(QRectF(90, 70, 20, 20), QColor("#00ff00"))
    painter.end()
    session.prepare("map.png", pixmap, "folder", geometry=CELL_GEOMETRY, viewport=bm.Size(400, 300))
    session.set_grid(False)
    session.set_grid_offset(10, 20)
    assert session.publish()


@pytest.mark.parametrize(
    "turns,player_map,player_shape,following_map,following_shape",
    [
        (0, (100, 80), (290, 200), (100, 80), (290, 200)),
        (1, (270, 50), (150, 240), (252, 75), (162, 217)),
        (2, (300, 220), (110, 100), (300, 220), (110, 100)),
        (3, (130, 250), (250, 60), (147, 225), (237, 82)),
    ],
)
@pytest.mark.parametrize("upright", [True, False])
@pytest.mark.parametrize("ratio", [1, 1.5])
def test_image_fog_and_geometry_rotate_together(
    session: MapSession,
    turns: int,
    player_map: tuple[int, int],
    player_shape: tuple[int, int],
    following_map: tuple[int, int],
    following_shape: tuple[int, int],
    upright: bool,
    ratio: float,
) -> None:
    prepare_scene(session)
    session.shapes.set_style(ShapeStyle(border_px=0, fill_color="#00ffff", fill_opacity=100))
    place(session, "rectangle", (6, 4), (8, 5))
    session.set_fog(True)
    session.set_dm_opacity(100)
    pixmap = session.pixmap
    mask = session.fog_mask
    assert pixmap is not None and mask is not None
    assert render(session).pixelColor(100, 80).name() == "#000000"
    session.paint_fog((100, 80), (100, 80), 36, reveal=True)
    session.paint_fog((290, 200), (290, 200), 36, reveal=True)
    mask_copy = mask.copy()
    map_copy = pixmap.toImage()
    shapes = session.shapes.shapes
    session.set_dm_preview_upright(upright)
    session.rotate(turns)
    for audience in Audience:
        image = render(session, audience, ratio=ratio)
        map_point, shape_point = player_map, player_shape
        if audience is Audience.DM:
            map_point = (100, 80) if upright else following_map
            shape_point = (290, 200) if upright else following_shape
        for point, expected in ((map_point, "#00ff00"), (shape_point, "#00ffff")):
            assert (
                image.pixelColor(round(point[0] * ratio), round(point[1] * ratio)).name()
                == expected
            )
        assert image.pixelColor(round(200 * ratio), round(150 * ratio)).name() == "#000000"
        if audience is Audience.PLAYERS:
            assert image.pixelColor(0, 0).name() == "#000000"
    assert session.pixmap is pixmap and session.fog_mask is mask
    assert pixmap.toImage() == map_copy and mask == mask_copy
    assert session.shapes.shapes == shapes
    assert not session.presentation_blocked


@pytest.mark.parametrize("turns", [1, 2, 3])
@pytest.mark.parametrize("upright", [True, False])
def test_rotated_preview_fog_and_shape_editing(
    window: MainWindow, turns: int, upright: bool
) -> None:
    session, preview = window.session, window.preview
    prepare_scene(session)
    session.set_dm_preview_upright(upright)
    session.rotate(turns)

    def point(space: Space, x: float, y: float) -> QPointF:
        return context_for(
            session, bm.Size(preview.width(), preview.height()), Audience.DM
        ).to_target(space, QPointF(x, y))

    def tap(space: Space, x: float, y: float) -> None:
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=point(space, x, y).toPoint())

    session.set_fog(True)
    session.set_brush_radii(10, 10)
    tap(Space.MAP, 100, 80)
    mask = session.fog_mask
    assert mask is not None and mask.pixelColor(100, 80).alpha() == 0
    assert mask.pixelColor(200, 150).alpha() == 255
    session.set_tool("circle")
    tap(Space.GRID, 2.5, 2.5)
    tap(Space.GRID, 4, 2.5)
    shape = session.shapes.selected
    assert isinstance(shape, CircleShape)
    assert (shape.cx, shape.cy, shape.radius) == (2.5, 2.5, 1.5)
    start, end = point(Space.GRID, 2.5, 2.5), point(Space.GRID, 3.5, 3.5)
    QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=start.toPoint())
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        end,
        preview.mapToGlobal(end),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(preview, event)
    QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=end.toPoint())
    assert session.shapes.selected == shape.translated(1, 1)
    session.set_tool("edit")
    tap(Space.GRID, 3.5, 3.5)
    tap(Space.GRID, 5.5, 3.5)
    resized = session.shapes.selected
    assert isinstance(resized, CircleShape) and resized.radius == 2
    session.shapes.select(None)
    tap(Space.GRID, 3.5, 3.5)
    assert session.shapes.selected_id is not None
    QTest.keyClick(preview, Qt.Key.Key_Delete)
    assert session.shapes.count == 0


def test_rotation_lifecycle_keeps_data_and_resets_only_orientation(session: MapSession) -> None:
    prepare_scene(session)
    place(session, "rectangle", (2, 2), (4, 3))
    selected = session.shapes.selected_id
    session.rotate(1)
    assert session.shared and session.shapes.selected_id == selected and session.tool == "select"
    session.set_dm_preview_upright(False)
    session.zoom(1)
    session.fit()
    session.set_viewport(bm.Size(500, 300))
    session.calibrate(bm.DisplayGeometry(1920, 100))
    assert session.view is not None and session.view.quarter_turns == 1
    session.blackout()
    session.publish()
    assert session.view.quarter_turns == 1
    session.save()
    store = session.settings.store
    assert isinstance(store, MemoryStore)
    assert all("quarter_turns" not in str(value) for value in store.values.values())
    pixmap = session.pixmap
    assert pixmap is not None
    session.prepare("map.png", pixmap, "folder")
    assert session.view is not None and session.view.quarter_turns == 0
    assert not session.dm_preview_upright
    assert not session.shared and session.shapes.count == 0


def test_projection_changes_cancel_pending_edits_and_revert_drag(session: MapSession) -> None:
    prepare_scene(session)
    place(session, "rectangle", (2, 2), (4, 3))
    shape = session.shapes.selected
    assert isinstance(shape, RectangleShape)
    session.shapes.press(QPointF(3, 2.5), tolerance=0.1)
    session.shapes.move(QPointF(4, 3.5))
    assert session.shapes.selected == shape.translated(1, 1)
    session.rotate(1)
    assert not session.shapes.pending and session.shapes.selected == shape
    session.set_tool("edit")
    session.shapes.press(QPointF(2, 2), tolerance=0.1)
    session.shapes.release(QPointF(2, 2))
    assert session.shapes.pending
    session.set_dm_preview_upright(False)
    assert not session.shapes.pending and session.shapes.selected == shape
    assert session.tool == "edit"


def test_preview_preference_persists_without_changing_player_view(window: MainWindow) -> None:
    session = window.session
    prepare_scene(session)
    session.rotate(1)
    before = render(session)
    view = session.view
    check = window.presentation_panel.upright_check
    assert check.isChecked()
    check.click()
    assert not check.isChecked() and not session.dm_preview_upright
    assert session.view is view and render(session) == before
    restored = MapSession(Settings(session.settings.store, window.report))
    assert not restored.dm_preview_upright
    assert session.settings.reset()
    defaults = MapSession(Settings(session.settings.store, window.report))
    assert defaults.dm_preview_upright


def test_invalid_or_unwritable_preview_preference_is_reported(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = window.settings
    settings.set("dm_preview_upright", "sideways")
    assert settings.dm_preview_upright()
    assert "Invalid preview mode" in window.log.toPlainText()

    def fail(key: str, value: object) -> None:
        raise OSError("preferences locked")

    monkeypatch.setattr(settings.store, "set", fail)
    window.presentation_panel.upright_check.click()
    assert window.presentation_panel.upright_check.isChecked()
    assert window.session.dm_preview_upright
    assert "preferences locked" in window.log.toPlainText()


def test_rotation_buttons_are_immediate_and_follow_map_ruler_availability(
    window: MainWindow,
) -> None:
    bar = window.tool_bar
    commands = (bar.rotate_cw_action, bar.rotate_ccw_action)
    assert not any(action.isEnabled() for action in commands)
    window.controller.prepare("tavern.png")
    for action in commands:
        assert action.isEnabled() and not action.isCheckable() and action.actionGroup() is None
        assert not action.icon().isNull() and "90" in action.toolTip()
    bar.rotate_cw_action.trigger()
    assert window.session.view is not None and window.session.view.quarter_turns == 1
    assert window.session.tool == "pan" and not window.session.shared
    bar.rotate_ccw_action.trigger()
    assert window.session.view.quarter_turns == 0
    window.controller.prepare_ruler()
    assert not any(action.isEnabled() for action in commands)


@pytest.mark.parametrize("turns", [1, 2, 3])
def test_rotated_fog_and_blocked_output_never_expose_the_scene(
    session: MapSession, turns: int
) -> None:
    prepare_scene(session)
    session.set_fog(True)
    session.rotate(turns)
    image = render(session)
    black = image.copy()
    black.fill(Qt.GlobalColor.black)
    assert image == black
    session.blackout()
    session.set_fog(False)
    session.rotate(1)
    assert render(session) == black
    assert session.publish()
    session.fail("test render failure")
    session.rotate(1)
    assert render(session) == black and session.presentation_blocked
    assert not session.publish()


def test_projection_changes_end_brush_and_player_pan_gestures(window: MainWindow) -> None:
    session, preview = window.session, window.preview
    prepare_scene(session)
    window.settings.set("screen", "window")
    assert window.controller.show()
    session.set_fog(True)
    session.set_brush_radii(10, 10)
    context = context_for(session, bm.Size(preview.width(), preview.height()), Audience.DM)
    start = context.to_target(Space.MAP, QPointF(100, 80))
    end = context.to_target(Space.MAP, QPointF(200, 150))

    def move(widget: QWidget, position: QPointF) -> None:
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            position,
            widget.mapToGlobal(position),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, event)

    QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=start.toPoint())
    session.rotate(1)
    move(preview, end)
    QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=end.toPoint())
    assert session.fog_mask is not None
    assert session.fog_mask.pixelColor(100, 80).alpha() == 0
    assert session.fog_mask.pixelColor(200, 150).alpha() == 255
    session.zoom(10)
    player = window.controller.window
    assert player is not None
    canvas = player.canvas
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPointF(400, 270).toPoint())
    session.rotate(1)
    before = session.view
    assert before is not None
    assert bm.pan(before, 20, 0, session.image, session.viewport) != before
    move(canvas, QPointF(420, 270))
    assert session.view == before
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton)
