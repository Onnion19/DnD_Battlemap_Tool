"""MapPreview input: pointer, keys, focus and cursor while a shape tool is active."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFocusEvent, QImage, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from shape_support import MAP_SIZE, Emissions, place, prepare

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import Size
from battlemap_manager.overlays import Audience, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import CircleShape, RectangleShape, ShapeStyle
from battlemap_manager.tools import PAN, REVEAL, SELECT
from battlemap_manager.view import MapPreview, context_for

CELL = 40.0
LEFT, RIGHT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.NoButton
BLUE = ShapeStyle(border_px=0, border_color="#0000ff", fill_color="#0000ff", fill_opacity=100)


@pytest.fixture
def preview(app: QApplication, session: MapSession) -> Iterator[MapPreview]:
    """A preview at 1:1 over the test map, so grid (x, y) sits at pixel (40 x, 40 y)."""
    prepare(session)
    widget = MapPreview(session)
    widget.resize(round(MAP_SIZE.width), round(MAP_SIZE.height))
    yield widget
    widget.close()
    app.processEvents()


def at(x: float, y: float) -> QPointF:
    return QPointF(x * CELL, y * CELL)


def send_mouse(
    preview: MapPreview,
    kind: QEvent.Type,
    position: QPointF,
    button: Qt.MouseButton,
    buttons: Qt.MouseButton,
    shift: bool,
) -> None:
    modifiers = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(kind, position, preview.mapToGlobal(position), button, buttons, modifiers)
    QApplication.sendEvent(preview, event)


def press(
    preview: MapPreview, x: float, y: float, *, button: Qt.MouseButton = LEFT, shift: bool = False
) -> None:
    send_mouse(preview, QEvent.Type.MouseButtonPress, at(x, y), button, button, shift)


def release(
    preview: MapPreview, x: float, y: float, *, button: Qt.MouseButton = LEFT, shift: bool = False
) -> None:
    send_mouse(preview, QEvent.Type.MouseButtonRelease, at(x, y), button, NONE, shift)


def move(
    preview: MapPreview, x: float, y: float, *, held: Qt.MouseButton = NONE, shift: bool = False
) -> None:
    send_mouse(preview, QEvent.Type.MouseMove, at(x, y), NONE, held, shift)


def tap(preview: MapPreview, x: float, y: float, *, shift: bool = False) -> None:
    press(preview, x, y, shift=shift)
    release(preview, x, y, shift=shift)


def key(preview: MapPreview, code: Qt.Key, kind: QEvent.Type = QEvent.Type.KeyPress) -> bool:
    """Send a key and report whether the preview accepted it, so the window did not get it."""
    event = QKeyEvent(kind, code, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(preview, event)
    return event.isAccepted()


def pixel(image: QImage, x: float, y: float) -> tuple[int, int, int]:
    ratio = image.devicePixelRatio()
    color = image.pixelColor(round(x * ratio), round(y * ratio))
    return color.red(), color.green(), color.blue()


def selected(session: MapSession) -> CircleShape:
    shape = session.shapes.selected
    assert isinstance(shape, CircleShape)
    return shape


def test_two_clicks_place_a_circle_snapped_to_the_grid(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("circle")
    tap(preview, 3.6, 2.4)
    assert session.shapes.anchor == QPointF(3.5, 2.5) and session.shapes.pending
    move(preview, 5.4, 2.6)
    ghost = session.shapes.ghost
    assert isinstance(ghost, CircleShape) and ghost.radius == 2.0
    assert session.shapes.count == 0
    tap(preview, 5.4, 2.6)
    shape = selected(session)
    assert (shape.cx, shape.cy, shape.radius) == (3.5, 2.5, 2.0)
    assert session.shapes.count == 1 and session.tool == SELECT


def test_press_drag_release_places_a_square_between_grid_corners(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("rectangle")
    press(preview, 1.1, 1.9)
    move(preview, 3.2, 3.1, held=LEFT)
    assert isinstance(session.shapes.ghost, RectangleShape)
    release(preview, 3.2, 3.1)
    shape = session.shapes.selected
    assert isinstance(shape, RectangleShape)
    assert (shape.x, shape.y, shape.w, shape.h) == (1, 2, 2, 1)


def test_the_standard_qtest_click_flow_places_shapes(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("circle")
    QTest.mouseClick(preview, LEFT, pos=QPoint(140, 100))
    QTest.mouseClick(preview, LEFT, pos=QPoint(220, 100))
    shape = selected(session)
    assert (shape.cx, shape.cy, shape.radius) == (3.5, 2.5, 2.0)


@pytest.mark.parametrize(
    ("size", "pixel_of_cell"),
    [
        (Size(400, 300), (140, 100)),
        (Size(800, 600), (280, 200)),
        (Size(600, 300), (240, 100)),
    ],
)
def test_the_pointer_maps_through_the_preview_scale_and_margins(
    preview: MapPreview, session: MapSession, size: Size, pixel_of_cell: tuple[int, int]
) -> None:
    preview.resize(round(size.width), round(size.height))
    session.set_tool("circle")
    QTest.mouseClick(preview, LEFT, pos=QPoint(*pixel_of_cell))
    assert session.shapes.anchor == QPointF(3.5, 2.5)


def test_a_click_outside_the_picture_starts_nothing(
    preview: MapPreview, session: MapSession
) -> None:
    preview.resize(600, 300)
    session.set_tool("circle")
    QTest.mouseClick(preview, LEFT, pos=QPoint(50, 100))
    assert session.shapes.anchor is None and not session.shapes.pending


def test_snapping_and_selection_follow_the_grid_offset(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_grid_offset(30, 20)  # 0.75 and 0.5 of a 40 px cell
    session.set_tool("circle")
    # The middle of the shifted cell (3, 2); without the offset this pixel is in cell (4, 3).
    QTest.mouseClick(preview, LEFT, pos=QPoint(170, 120))
    assert session.shapes.anchor == QPointF(3.5, 2.5)
    QTest.mouseClick(preview, LEFT, pos=QPoint(250, 120))
    shape = selected(session)
    assert (shape.cx, shape.cy, shape.radius) == (3.5, 2.5, 2.0)
    # Deselect, then click 4 px inside the right edge (x = 170 + 80): that pixel only lands
    # inside the circle when the pointer honors the offset.
    QTest.mouseClick(preview, LEFT, pos=QPoint(20, 20))
    assert session.shapes.selected is None
    QTest.mouseClick(preview, LEFT, pos=QPoint(246, 120))
    assert session.shapes.selected == shape


def test_hovering_marks_the_snapped_cell_without_touching_the_players(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("circle")
    changed, aids = Emissions(session.changed), Emissions(session.shapes.aids_changed)
    move(preview, 6.2, 4.9)
    assert session.shapes.hover == QPointF(6.5, 4.5)
    assert aids.count == 1 and changed.count == 0
    move(preview, 6.4, 4.6)
    assert aids.count == 1
    move(preview, 7.1, 4.6)
    assert session.shapes.hover == QPointF(7.5, 4.5)
    assert aids.count == 2 and changed.count == 0


def test_leaving_the_preview_drops_the_hover_marker(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("circle")
    move(preview, 2.2, 2.2)
    assert session.shapes.hover is not None
    QApplication.sendEvent(preview, QEvent(QEvent.Type.Leave))
    assert session.shapes.hover is None


def test_clicking_selects_and_dragging_moves_a_shape_by_whole_cells(
    preview: MapPreview, session: MapSession
) -> None:
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    tap(preview, 8.5, 6.5)
    assert session.shapes.selected_id is None
    press(preview, 3.5, 2.5)
    assert session.shapes.selected_id == identity
    move(preview, 5.1, 3.4, held=LEFT)
    shape = selected(session)
    assert (shape.cx, shape.cy) == (5.5, 3.5)
    release(preview, 5.1, 3.4)
    assert (selected(session).cx, selected(session).cy) == (5.5, 3.5)
    assert session.shapes.count == 1 and not session.shapes.pending


@pytest.mark.parametrize(
    ("width", "outside_px", "selects"),
    [(400, 5, True), (400, 10, False), (800, 5, True), (800, 12, False)],
)
def test_the_selection_slop_is_a_few_screen_pixels_at_any_scale(
    preview: MapPreview, session: MapSession, width: int, outside_px: int, selects: bool
) -> None:
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.shapes.select(None)
    preview.resize(width, width * 3 // 4)
    cell = width / 10
    # The circle's right edge is at cell 4.5.
    QTest.mouseClick(preview, LEFT, pos=QPoint(round(4.5 * cell + outside_px), round(2.5 * cell)))
    assert (session.shapes.selected_id == identity) is selects


def test_the_cursor_follows_the_tool_and_what_is_under_it(
    preview: MapPreview, session: MapSession
) -> None:
    assert preview.cursor().shape() == Qt.CursorShape.ArrowCursor
    session.set_tool("circle")
    assert preview.cursor().shape() == Qt.CursorShape.CrossCursor
    session.set_tool("rectangle")
    assert preview.cursor().shape() == Qt.CursorShape.CrossCursor
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert session.tool == SELECT
    assert preview.cursor().shape() == Qt.CursorShape.ArrowCursor
    move(preview, 3.5, 2.5)
    assert preview.cursor().shape() == Qt.CursorShape.SizeAllCursor
    move(preview, 8.5, 6.5)
    assert preview.cursor().shape() == Qt.CursorShape.ArrowCursor
    session.set_fog(True)
    assert session.tool == REVEAL and preview.cursor().shape() == Qt.CursorShape.CrossCursor
    session.set_fog(False)
    assert session.tool == PAN and preview.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_a_dragged_shape_keeps_the_move_cursor_when_the_pointer_runs_ahead(
    preview: MapPreview, session: MapSession
) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    press(preview, 3.5, 2.5)
    move(preview, 9.0, 6.0, held=LEFT)
    assert preview.cursor().shape() == Qt.CursorShape.SizeAllCursor
    release(preview, 9.0, 6.0)


@pytest.mark.parametrize("code", [Qt.Key.Key_Delete, Qt.Key.Key_Backspace])
def test_delete_and_backspace_remove_the_selected_shape(
    preview: MapPreview, session: MapSession, code: Qt.Key
) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert key(preview, code)
    assert session.shapes.count == 0 and session.shapes.selected_id is None
    assert not key(preview, code)


def test_escape_backs_out_one_step_at_a_time(preview: MapPreview, session: MapSession) -> None:
    session.set_tool("circle")
    tap(preview, 3.5, 2.5)
    assert session.shapes.pending
    assert key(preview, Qt.Key.Key_Escape)
    assert not session.shapes.pending and session.tool == "circle"
    assert key(preview, Qt.Key.Key_Escape)
    assert session.tool == SELECT
    assert not key(preview, Qt.Key.Key_Escape)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert key(preview, Qt.Key.Key_Escape)
    assert session.shapes.selected_id is None and session.shapes.count == 1
    assert not key(preview, Qt.Key.Key_Escape)


def test_escape_undoes_a_drag_in_progress(preview: MapPreview, session: MapSession) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    press(preview, 3.5, 2.5)
    move(preview, 6.5, 2.5, held=LEFT)
    assert (selected(session).cx, selected(session).cy) == (6.5, 2.5)
    assert key(preview, Qt.Key.Key_Escape)
    assert (selected(session).cx, selected(session).cy) == (3.5, 2.5)
    release(preview, 6.5, 2.5)
    assert (selected(session).cx, selected(session).cy) == (3.5, 2.5)


def test_other_keys_are_left_for_the_window(preview: MapPreview, session: MapSession) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert not key(preview, Qt.Key.Key_A)
    assert not key(preview, Qt.Key.Key_Return)
    assert session.shapes.count == 1


def test_shift_squares_the_rectangle_from_the_keyboard_or_the_mouse(
    preview: MapPreview, session: MapSession
) -> None:
    def sides() -> tuple[float, float]:
        ghost = session.shapes.ghost
        assert isinstance(ghost, RectangleShape)
        return ghost.w, ghost.h

    session.set_tool("rectangle")
    tap(preview, 1.0, 1.0)
    move(preview, 4.0, 2.0)
    assert sides() == (3, 1)
    assert key(preview, Qt.Key.Key_Shift)
    assert sides() == (3, 3)
    key(preview, Qt.Key.Key_Shift, QEvent.Type.KeyRelease)
    assert sides() == (3, 1)
    move(preview, 4.0, 2.0, shift=True)
    assert sides() == (3, 3)
    QApplication.sendEvent(preview, QFocusEvent(QEvent.Type.FocusOut))
    assert sides() == (3, 1)


def test_shift_held_on_the_second_click_places_an_exact_square(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("rectangle")
    tap(preview, 1.0, 1.0)
    press(preview, 4.0, 2.0, shift=True)
    release(preview, 4.0, 2.0, shift=True)
    shape = session.shapes.selected
    assert isinstance(shape, RectangleShape) and (shape.w, shape.h) == (3, 3)


def test_a_shape_tool_never_pans_paints_fog_or_shows_the_brush(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_fog(True)
    session.zoom(4)
    assert session.fog_mask is not None and session.view is not None
    mask = session.fog_mask.copy()
    middle = (session.view.center_x, session.view.center_y)
    ring = QPoint(240, 150)
    move(preview, 5.0, 3.75)

    assert session.tool == REVEAL
    assert pixel(preview.grab().toImage(), ring.x(), ring.y()) == (255, 255, 255)

    session.set_tool("select")
    move(preview, 5.0, 3.75)
    assert pixel(preview.grab().toImage(), ring.x(), ring.y())[0] < 100
    QTest.mouseClick(preview, LEFT, pos=QPoint(60, 40))
    assert session.fog_mask == mask
    assert (session.view.center_x, session.view.center_y) == middle

    session.set_tool("pan")
    QTest.mouseClick(preview, LEFT, pos=QPoint(60, 40))
    assert (session.view.center_x, session.view.center_y) != middle


def test_fog_tools_paint_through_a_shape_instead_of_selecting_it(
    preview: MapPreview, session: MapSession
) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_fog(True)
    assert session.fog_mask is not None
    mask, shapes = session.fog_mask.copy(), session.shapes.shapes
    assert session.tool == REVEAL
    tap(preview, 3.5, 2.5)
    assert session.fog_mask != mask
    assert session.shapes.shapes == shapes


def test_right_drag_still_pans_while_a_shape_tool_is_active(
    preview: MapPreview, session: MapSession
) -> None:
    session.zoom(4)
    session.set_tool("circle")
    assert session.view is not None
    before = (session.view.center_x, session.view.center_y)
    press(preview, 2.0, 2.0, button=RIGHT)
    move(preview, 7.0, 5.0, held=RIGHT)
    release(preview, 7.0, 5.0, button=RIGHT)
    assert (session.view.center_x, session.view.center_y) != before
    assert not session.shapes.pending and session.shapes.count == 0


def test_the_ruler_ignores_shape_input(preview: MapPreview, session: MapSession) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool("rectangle")
    preview.ruler = True
    tap(preview, 3.0, 2.0)
    move(preview, 5.0, 3.0)
    assert session.shapes.anchor is None and session.shapes.hover is None
    assert not key(preview, Qt.Key.Key_Delete)
    assert session.shapes.count == 1


def test_keys_do_nothing_while_the_players_see_nothing(
    preview: MapPreview, session: MapSession
) -> None:
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.blackout()
    assert session.tool == PAN
    assert not key(preview, Qt.Key.Key_Delete)
    assert session.shapes.count == 1
    assert session.publish()
    session.shapes.select("shape-1")
    assert key(preview, Qt.Key.Key_Delete)
    assert session.shapes.count == 0


def test_the_preview_takes_focus_on_click_so_keys_reach_it(preview: MapPreview) -> None:
    assert preview.focusPolicy() == Qt.FocusPolicy.ClickFocus


def test_choosing_a_shape_tool_hands_the_preview_the_keyboard(
    preview: MapPreview, session: MapSession
) -> None:
    assert preview.focusWidget() is None
    session.set_fog(True)
    assert session.tool == REVEAL
    assert preview.focusWidget() is None
    session.set_tool(PAN)
    assert preview.focusWidget() is None
    session.set_tool("circle")
    assert session.tool == "circle" and preview.focusWidget() is preview


def test_other_updates_do_not_steal_the_keyboard_back(
    preview: MapPreview, session: MapSession
) -> None:
    session.set_tool("circle")
    preview.clearFocus()
    assert preview.focusWidget() is None
    session.set_grid(True)
    session.set_tool("circle")
    session.shapes.select(None)
    assert preview.focusWidget() is None
    session.set_tool(SELECT)
    assert preview.focusWidget() is preview


def cell_pixel(preview: MapPreview, x: float, y: float) -> QPoint:
    size = Size(preview.width(), preview.height())
    context = context_for(preview.session, size, Audience.DM)
    return context.transform(Space.GRID).map(QPointF(x, y)).toPoint()


def test_clicks_on_the_preview_show_the_shape_on_both_screens(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    player = window.controller.window
    session, preview = window.session, window.preview
    assert player is not None and session.view is not None
    session.shapes.set_style(BLUE)
    session.set_tool("circle")
    size = Size(preview.width(), preview.height())
    dm = context_for(session, size, Audience.DM)
    centre = dm.from_target(Space.GRID, QPointF(preview.width() / 2, preview.height() / 2))
    cx, cy = int(centre.x()) + 0.5, int(centre.y()) + 0.5
    QTest.mouseClick(preview, LEFT, pos=cell_pixel(preview, cx, cy))
    QTest.mouseClick(preview, LEFT, pos=cell_pixel(preview, cx + 1.5, cy))
    shape = selected(session)
    assert (shape.cx, shape.cy, shape.radius) == (cx, cy, 1.5)

    dm_spot = cell_pixel(preview, cx, cy)
    assert pixel(preview.grab().toImage(), dm_spot.x(), dm_spot.y()) == (0, 0, 255)
    players = context_for(session, session.viewport, Audience.PLAYERS)
    spot = players.transform(Space.GRID).map(QPointF(cx, cy))
    assert pixel(player.canvas.grab().toImage(), spot.x(), spot.y()) == (0, 0, 255)


@pytest.mark.parametrize("how", ["close map", "escape on the player screen", "another map"])
def test_stopping_the_cast_or_changing_the_map_clears_the_shapes(
    window: MainWindow, how: str
) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert window.session.shapes.count == 1
    if how == "close map":
        window.controller.close_map()
    elif how == "another map":
        window.controller.prepare("dungeons/crypt.webp")
    else:
        assert window.controller.window is not None
        QTest.keyClick(window.controller.window, Qt.Key.Key_Escape)
    assert window.session.shapes.count == 0
    assert window.session.shapes.selected_id is None
    assert window.session.tool == PAN


def test_losing_the_screen_hides_the_shapes_without_losing_them(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    window.controller.suspend()
    assert not window.session.shared and window.session.tool == PAN
    assert window.session.shapes.count == 1
    assert window.controller.show()
    assert window.session.shared and window.session.shapes.count == 1
