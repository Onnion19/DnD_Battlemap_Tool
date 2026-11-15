"""The shape editor: placing, selecting, moving, restyling, editing and deleting shapes."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter
from shape_support import DiamondShape, Emissions, click, place, prepare, render

from battlemap_manager.overlays import Audience, Overlay, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import (
    MAX_SHAPES,
    CircleShape,
    GenericShape,
    RectangleShape,
    ShapeStyle,
)
from battlemap_manager.tools import EDIT, PAN, SELECT

CUSTOM = ShapeStyle(border_px=6, border_color="#00ff00", fill_color="#0000ff", fill_opacity=70)


class Note:
    """A drawable that is not a shape, as other features will add."""

    def bounds(self) -> QRectF:
        return QRectF(0, 0, 1, 1)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        painter.drawRect(self.bounds())


def only(session: MapSession) -> GenericShape:
    (shape,) = session.shapes.shapes
    return shape


def shape_style(entry: Overlay) -> ShapeStyle:
    drawable = entry.drawable
    assert isinstance(drawable, GenericShape)
    return drawable.style


def test_a_circle_by_two_clicks_snaps_its_centre_and_radius(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    click(session, 3.2, 2.7)
    assert session.shapes.anchor == QPointF(3.5, 2.5)
    assert session.shapes.count == 0
    click(session, 5.4, 2.6)
    assert only(session) == CircleShape(3.5, 2.5, 2.0)
    assert session.tool == SELECT
    assert session.shapes.anchor is None


def test_a_circle_by_press_drag_release(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    shapes = session.shapes
    shapes.press(QPointF(3.2, 2.7), tolerance=0.1)
    shapes.move(QPointF(4.4, 2.6))
    assert shapes.ghost == CircleShape(3.5, 2.5, 1.0)
    shapes.release(QPointF(5.4, 2.6))
    assert only(session) == CircleShape(3.5, 2.5, 2.0)
    assert session.tool == SELECT


def test_a_circle_fits_within_one_cell(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.2, 2.7), (3.9, 2.1))
    assert only(session) == CircleShape(3.5, 2.5, 0.5)


def test_a_release_that_never_left_the_anchor_cell_keeps_the_anchor(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    session.shapes.press(QPointF(3.2, 2.7), tolerance=0.1)
    session.shapes.release(QPointF(3.4, 2.6))
    assert session.shapes.count == 0
    assert session.shapes.anchor == QPointF(3.5, 2.5)


def test_rectangle_corners_snap_to_grid_intersections(session: MapSession) -> None:
    prepare(session)
    place(session, "rectangle", (1.2, 1.8), (4.6, 3.4))
    assert only(session) == RectangleShape(1, 2, 4, 1)


def test_rectangle_corners_can_be_picked_in_any_order(session: MapSession) -> None:
    prepare(session)
    place(session, "rectangle", (5, 4), (2, 1))
    assert only(session) == RectangleShape(2, 1, 3, 3)


def test_two_clicks_on_one_corner_make_a_one_cell_rectangle(session: MapSession) -> None:
    prepare(session)
    place(session, "rectangle", (2, 2), (2, 2))
    assert only(session) == RectangleShape(2, 2, 1, 1)


def test_shift_makes_the_rectangle_an_exact_square(session: MapSession) -> None:
    prepare(session)
    place(session, "rectangle", (2, 2), (6, 3), constrain=True)
    assert only(session) == RectangleShape(2, 2, 4, 4)


def test_shift_reshapes_the_ghost_without_a_pointer_move(session: MapSession) -> None:
    prepare(session)
    session.set_tool("rectangle")
    shapes = session.shapes
    click(session, 2, 2)
    shapes.move(QPointF(6, 3))
    assert shapes.ghost == RectangleShape(2, 2, 4, 1)
    aids = Emissions(shapes.aids_changed)
    shapes.set_constrain(True)
    assert shapes.ghost == RectangleShape(2, 2, 4, 4)
    assert aids.count == 1
    shapes.set_constrain(True)
    assert aids.count == 1
    shapes.set_constrain(False)
    assert shapes.ghost == RectangleShape(2, 2, 4, 1)


def test_the_ghost_previews_what_the_next_click_places(session: MapSession) -> None:
    prepare(session)
    session.set_tool("rectangle")
    shapes = session.shapes
    assert shapes.ghost is None
    click(session, 2, 2)
    shapes.move(QPointF(5.2, 4.4))
    ghost = shapes.ghost
    assert ghost == RectangleShape(2, 2, 3, 2)
    click(session, 5.2, 4.4)
    assert only(session) == ghost
    assert shapes.ghost is None


def test_new_shapes_and_their_ghost_start_with_the_default_style(session: MapSession) -> None:
    prepare(session)
    session.shapes.set_style(CUSTOM)
    session.set_tool("circle")
    click(session, 3.5, 2.5)
    session.shapes.move(QPointF(5.5, 2.5))
    ghost = session.shapes.ghost
    assert ghost is not None
    assert ghost.style == CUSTOM
    click(session, 5.5, 2.5)
    assert only(session).style == CUSTOM


def test_hover_marks_where_the_first_click_would_anchor(session: MapSession) -> None:
    prepare(session)
    session.set_tool("rectangle")
    shapes = session.shapes
    aids = Emissions(shapes.aids_changed)
    shapes.move(QPointF(2.4, 3.6))
    assert shapes.hover == QPointF(2, 4)
    assert aids.count == 1
    shapes.move(QPointF(2.45, 3.55))
    assert aids.count == 1
    shapes.move(QPointF(12, 3))
    assert shapes.hover is None
    assert aids.count == 2
    shapes.move(QPointF(2.4, 3.6))
    shapes.leave()
    assert shapes.hover is None
    assert aids.count == 4


def test_pointer_moves_only_notify_the_dm_aids(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    shapes = session.shapes
    click(session, 3.5, 2.5)
    scene, selection, aids = (
        Emissions(session.changed),
        Emissions(shapes.changed),
        Emissions(shapes.aids_changed),
    )
    for x in (4.0, 5.0, 6.0):
        shapes.move(QPointF(x, 2.5))
    assert (scene.count, selection.count, aids.count) == (0, 0, 3)


def test_a_first_click_outside_the_image_is_ignored(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    for x, y in ((12.0, 3.0), (-0.5, 3.0), (3.0, 8.0)):
        click(session, x, y)
        assert session.shapes.anchor is None
    assert session.shapes.count == 0


def test_input_that_cannot_apply_is_ignored(session: MapSession) -> None:
    click(session, 1, 1)
    assert session.shapes.anchor is None
    prepare(session, shared=False)
    session.set_tool("circle")
    click(session, 3.5, 2.5)
    assert session.shapes.anchor is None
    assert session.publish()
    session.set_tool("circle")
    for x, y in ((math.nan, 2.0), (math.inf, 2.0), (2.0, -math.inf)):
        click(session, x, y)
        session.shapes.move(QPointF(x, y))
    assert session.shapes.anchor is None
    assert session.shapes.hover is None
    assert session.shapes.hit_test(QPointF(math.nan, 1), 0.1) is None


def test_shapes_are_player_visible_grid_overlays_stacked_in_creation_order(
    session: MapSession,
) -> None:
    prepare(session)
    first = place(session, "circle", (2.5, 2.5), (3.5, 2.5))
    second = place(session, "rectangle", (4, 1), (6, 3))
    entries = session.shapes.entries
    assert [entry.identity for entry in entries] == [first, second]
    assert [entry.order for entry in entries] == [0, 1]
    assert all(
        entry.space is Space.GRID and entry.audience is Audience.PLAYERS for entry in entries
    )
    assert all(entry.visible for entry in entries)


def test_identities_are_not_reused_and_restart_with_a_new_map(session: MapSession) -> None:
    prepare(session)
    first = place(session, "circle", (2.5, 2.5), (3.5, 2.5))
    assert session.shapes.delete_selected()
    second = place(session, "circle", (2.5, 2.5), (3.5, 2.5))
    assert first != second
    prepare(session)
    assert place(session, "circle", (2.5, 2.5), (3.5, 2.5)) == first


def test_a_placed_shape_is_drawn_for_players_and_the_dm(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    for audience in Audience:
        image = render(session, audience)
        assert image.pixelColor(140, 100).red() > 60
        assert image.pixelColor(200, 200).red() == 0


def test_a_map_holds_at_most_the_maximum_number_of_shapes(session: MapSession) -> None:
    prepare(session)
    for _ in range(MAX_SHAPES):
        last = place(session, "circle", (3.5, 2.5), (3.5, 2.5))
    messages: list[str] = []
    session.error.connect(messages.append)
    session.set_tool("circle")
    click(session, 5.5, 4.5)
    assert session.shapes.anchor is None
    assert session.shapes.count == MAX_SHAPES
    assert len(messages) == 1
    assert str(MAX_SHAPES) in messages[0]
    session.shapes.select(last)
    session.set_tool(EDIT)
    click(session, 5.5, 4.5)
    click(session, 7.5, 4.5)
    assert session.shapes.count == MAX_SHAPES
    assert session.shapes.selected == CircleShape(5.5, 4.5, 2.0)
    assert len(messages) == 1


def test_switching_tools_abandons_the_pending_shape(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    click(session, 3.5, 2.5)
    assert session.shapes.pending
    session.set_tool(PAN)
    assert not session.shapes.pending
    assert session.shapes.anchor is None
    assert session.shapes.ghost is None


def test_the_selection_survives_pan_but_not_a_creation_tool(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool(PAN)
    assert session.shapes.selected_id == identity
    session.set_tool(SELECT)
    assert session.shapes.selected_id == identity
    session.set_tool("rectangle")
    assert session.shapes.selected_id is None
    session.set_tool(SELECT)
    assert session.shapes.selected_id is None


def test_select_picks_the_topmost_shape_under_the_click(session: MapSession) -> None:
    prepare(session)
    below = place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    above = place(session, "circle", (4.5, 2.5), (5.5, 2.5))
    click(session, 4.5, 2.5)
    assert session.shapes.selected_id == above
    click(session, 2.0, 2.5)
    assert session.shapes.selected_id == below


def test_clicking_empty_space_deselects(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert session.shapes.selected_id is not None
    click(session, 8.5, 6.5)
    assert session.shapes.selected_id is None


def test_a_hollow_shape_does_not_swallow_clicks_inside_it(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    session.shapes.set_style(replace(session.shapes.style, fill_opacity=0))
    click(session, 3.5, 2.5)
    assert session.shapes.selected_id is None
    click(session, 5.5, 2.5)
    assert session.shapes.selected_id == identity


def test_the_click_slop_widens_the_target_of_a_thin_outline(session: MapSession) -> None:
    prepare(session)
    session.shapes.set_style(ShapeStyle(border_px=0, fill_opacity=0))
    identity = place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    click(session, 5.7, 2.5, tolerance=0.1)
    assert session.shapes.selected_id is None
    click(session, 5.7, 2.5, tolerance=0.25)
    assert session.shapes.selected_id == identity


def test_select_by_identity_rejects_unknown_shapes(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.shapes.select(None)
    assert session.shapes.selected is None
    session.shapes.select(identity)
    assert session.shapes.selected_id == identity
    with pytest.raises(KeyError, match="nope"):
        session.shapes.select("nope")
    assert session.shapes.selected_id == identity


def test_dragging_moves_a_shape_in_whole_cells(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    shapes = session.shapes
    shapes.press(QPointF(3.6, 2.4), tolerance=0.1)
    assert shapes.pending
    shapes.move(QPointF(5.3, 2.5))
    assert only(session) == CircleShape(5.5, 2.5, 1.0)
    shapes.move(QPointF(4.9, 3.6))
    assert only(session) == CircleShape(4.5, 3.5, 1.0)
    scene = Emissions(session.changed)
    shapes.move(QPointF(4.8, 3.5))
    assert scene.count == 0
    shapes.release(QPointF(4.8, 3.5))
    assert not shapes.pending
    shapes.move(QPointF(8.0, 6.0))
    assert only(session) == CircleShape(4.5, 3.5, 1.0)
    assert shapes.selected_id == identity


def test_dragging_keeps_the_style_and_stacking(session: MapSession) -> None:
    prepare(session)
    session.shapes.set_style(CUSTOM)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (6, 4), (8, 6))
    session.shapes.select(session.shapes.entries[0].identity)
    session.shapes.press(QPointF(3.5, 2.5), tolerance=0.1)
    session.shapes.move(QPointF(4.5, 2.5))
    moved = session.shapes.entries[0]
    assert (moved.order, shape_style(moved)) == (0, CUSTOM)
    assert [entry.order for entry in session.shapes.entries] == [0, 1]


def test_dragging_cannot_push_the_centre_off_the_image(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.shapes.press(QPointF(3.5, 2.5), tolerance=0.1)
    session.shapes.move(QPointF(40, 40))
    assert only(session).center == QPointF(9.5, 7.5)
    session.shapes.move(QPointF(-40, -40))
    assert only(session).center == QPointF(0.5, 0.5)


def test_escape_during_a_drag_puts_the_shape_back(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    original = only(session)
    session.shapes.press(QPointF(3.5, 2.5), tolerance=0.1)
    session.shapes.move(QPointF(6.5, 2.5))
    assert only(session) != original
    assert session.shapes.cancel()
    assert only(session) == original
    assert not session.shapes.pending


def test_a_drag_that_starts_on_empty_space_moves_nothing(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    original = only(session)
    scene = Emissions(session.changed)
    session.shapes.press(QPointF(8.5, 6.5), tolerance=0.1)
    session.shapes.move(QPointF(9.5, 6.5))
    assert not session.shapes.pending
    assert only(session) == original
    assert scene.count == 0


def test_editing_a_circle_keeps_its_style_and_identity(session: MapSession) -> None:
    prepare(session)
    session.shapes.set_style(CUSTOM)
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool(EDIT)
    assert session.tool == EDIT
    assert session.shapes.kind is CircleShape
    click(session, 6.5, 4.5)
    click(session, 8.5, 4.5)
    assert only(session) == CircleShape(6.5, 4.5, 2.0, style=CUSTOM)
    assert session.shapes.selected_id == identity
    assert session.shapes.count == 1
    assert session.tool == SELECT


def test_editing_a_rectangle_picks_two_new_corners(session: MapSession) -> None:
    prepare(session)
    session.shapes.set_style(CUSTOM)
    place(session, "rectangle", (1, 1), (3, 3))
    session.set_tool(EDIT)
    assert session.shapes.kind is RectangleShape
    click(session, 2, 2)
    click(session, 6, 5)
    assert only(session) == RectangleShape(2, 2, 4, 3, style=CUSTOM)


def test_the_original_stays_until_the_new_size_is_placed(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    original = only(session)
    session.set_tool(EDIT)
    click(session, 6.5, 4.5)
    session.shapes.move(QPointF(8.5, 4.5))
    assert only(session) == original
    assert session.shapes.ghost == CircleShape(6.5, 4.5, 2.0)
    assert session.shapes.cancel()
    assert (session.tool, session.shapes.anchor) == (EDIT, None)
    assert only(session) == original
    assert session.shapes.cancel()
    assert session.tool == SELECT
    assert session.shapes.selected_id == identity


def test_selecting_another_shape_leaves_edit(session: MapSession) -> None:
    prepare(session)
    first = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (6, 4), (8, 6))
    session.set_tool(EDIT)
    session.shapes.select(first)
    assert session.tool == SELECT
    assert session.shapes.selected_id == first


def test_delete_removes_the_selected_shape(session: MapSession) -> None:
    prepare(session)
    kept = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (6, 4), (8, 6))
    assert session.shapes.delete_selected()
    assert [entry.identity for entry in session.shapes.entries] == [kept]
    assert session.shapes.selected_id is None
    assert not session.shapes.delete_selected()
    assert session.shapes.count == 1


def test_deleting_while_editing_returns_to_select(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool(EDIT)
    click(session, 6.5, 4.5)
    assert session.shapes.pending
    assert session.shapes.delete_selected()
    assert session.tool == SELECT
    assert not session.shapes.pending
    assert session.shapes.count == 0


def test_remove_all_clears_the_shapes_but_not_other_overlays(session: MapSession) -> None:
    prepare(session)
    session.add_overlay(Overlay("note", Note(), Space.GRID, Audience.DM, 7))
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (6, 4), (8, 6))
    scene = Emissions(session.changed)
    assert session.shapes.remove_all() == 2
    assert [entry.identity for entry in session.overlays] == ["note"]
    assert session.shapes.selected_id is None
    assert scene.count == 1
    assert session.shapes.remove_all() == 0
    assert scene.count == 1


def test_remove_all_while_editing_returns_to_select(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool(EDIT)
    assert session.shapes.remove_all() == 1
    assert session.tool == SELECT


def test_escape_unwinds_one_step_at_a_time(session: MapSession) -> None:
    prepare(session)
    shapes = session.shapes
    assert not shapes.cancel()
    identity = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    session.set_tool("rectangle")
    click(session, 1, 1)
    assert shapes.cancel()
    assert (shapes.anchor, session.tool) == (None, "rectangle")
    assert shapes.cancel()
    assert session.tool == SELECT
    shapes.select(identity)
    assert shapes.cancel()
    assert shapes.selected_id is None
    assert not shapes.cancel()


def test_set_style_restyles_the_selection_and_becomes_the_default(session: MapSession) -> None:
    prepare(session)
    assert session.shapes.style == ShapeStyle()
    session.shapes.set_style(CUSTOM)
    assert session.shapes.style == CUSTOM
    assert session.shapes.count == 0
    first = place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert session.shapes.selected is not None
    assert session.shapes.selected.style == CUSTOM
    other = replace(CUSTOM, border_px=1.0, fill_opacity=0)
    second = place(session, "circle", (6.5, 4.5), (7.5, 4.5))
    session.shapes.set_style(other)
    by_identity = {entry.identity: shape_style(entry) for entry in session.shapes.entries}
    assert by_identity == {first: CUSTOM, second: other}
    session.shapes.select(first)
    assert session.shapes.style == CUSTOM


def test_changing_the_style_notifies_the_scene_and_the_panel(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    scene, selection = Emissions(session.changed), Emissions(session.shapes.changed)
    session.shapes.set_style(CUSTOM)
    assert (scene.count, selection.count) == (1, 1)
    session.shapes.set_style(CUSTOM)
    assert (scene.count, selection.count) == (1, 2)


def test_a_kind_registered_later_works_without_editor_changes(
    session: MapSession, shape_registry: dict[str, type[GenericShape]]
) -> None:
    prepare(session)
    shape_registry["diamond"] = DiamondShape
    shapes = session.shapes
    identity = place(session, "diamond", (3.5, 2.5), (5.5, 3.5))
    assert only(session) == DiamondShape(3.5, 2.5, 3.0)
    shapes.press(QPointF(3.5, 2.5), tolerance=0.1)
    shapes.move(QPointF(4.5, 2.5))
    shapes.release(QPointF(4.5, 2.5))
    assert only(session) == DiamondShape(4.5, 2.5, 3.0)
    session.set_tool(EDIT)
    assert shapes.kind is DiamondShape
    click(session, 6.5, 4.5)
    click(session, 6.5, 6.5)
    assert only(session) == DiamondShape(6.5, 4.5, 2.0)
    assert shapes.selected_id == identity
    assert shapes.delete_selected()
    assert shapes.count == 0
