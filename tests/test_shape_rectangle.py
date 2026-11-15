from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from shape_support import add_shape, prepare, render

from battlemap_manager.model import Size
from battlemap_manager.overlays import Audience
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import RectangleShape, ShapeStyle
from battlemap_manager.shapes.rectangle import MAX_SPAN


def span(
    ax: float, ay: float, bx: float, by: float, *, constrain: bool = False
) -> tuple[float, ...]:
    shape = RectangleShape.from_anchor(QPointF(ax, ay), QPointF(bx, by), constrain=constrain)
    return (shape.x, shape.y, shape.w, shape.h)


def test_anchor_snaps_to_the_nearest_grid_intersection() -> None:
    assert RectangleShape.snap_anchor(QPointF(2.4, 2.6)) == QPointF(2, 3)
    assert RectangleShape.snap_anchor(QPointF(2.5, 2.5)) == QPointF(3, 3)
    assert RectangleShape.snap_anchor(QPointF(-0.4, -0.6)) == QPointF(0, -1)


def test_opposite_corners_snap_and_normalise_in_every_direction() -> None:
    assert span(2, 3, 5.2, 6.8) == (2, 3, 3, 4)
    assert span(2, 3, 0.6, 0.4) == (1, 0, 1, 3)
    assert span(2, 3, 5, 0) == (2, 0, 3, 3)
    assert span(2, 3, -1.4, 5.4) == (-1, 3, 3, 2)
    assert span(2.4, 2.6, 4.6, 5.4) == (2, 3, 3, 2)


def test_a_corner_on_the_anchor_leaves_a_one_cell_side_growing_right_and_down() -> None:
    assert span(2, 3, 2.2, 3.1) == (2, 3, 1, 1)
    assert span(2, 3, 2.2, 6) == (2, 3, 1, 3)
    assert span(2, 3, 6, 2.9) == (2, 3, 4, 1)


def test_shift_makes_a_square_from_the_longer_side_keeping_the_direction() -> None:
    assert span(2, 3, 5, 4, constrain=True) == (2, 3, 3, 3)
    assert span(2, 3, -1, 4, constrain=True) == (-1, 3, 3, 3)
    assert span(2, 3, 3, -2, constrain=True) == (2, -2, 5, 5)
    assert span(2, 3, 2, 7, constrain=True) == (2, 3, 4, 4)
    assert span(2, 3, 2, 3, constrain=True) == (2, 3, 1, 1)


def test_size_is_capped_in_both_directions_and_total_for_finite_input() -> None:
    assert span(0, 0, 1000, 5) == (0, 0, MAX_SPAN, 5)
    assert span(0, 0, -1000, -1000) == (-MAX_SPAN, -MAX_SPAN, MAX_SPAN, MAX_SPAN)
    assert span(0, 0, 1e12, -1e12, constrain=True) == (0, -MAX_SPAN, MAX_SPAN, MAX_SPAN)


def test_the_style_is_carried_into_the_new_shape() -> None:
    style = ShapeStyle(2, "#112233", "#445566", 80)
    shape = RectangleShape.from_anchor(QPointF(1, 1), QPointF(4, 3), style=style)
    assert shape.style == style
    assert RectangleShape.from_anchor(QPointF(1, 1), QPointF(4, 3)).style == ShapeStyle()


def test_signed_distance_is_the_exact_box_distance() -> None:
    box = RectangleShape(0, 0, 4, 2)
    assert box.signed_distance(2, 1) == -1
    assert box.signed_distance(0, 1) == 0
    assert box.signed_distance(1, 0.5) == -0.5
    assert box.signed_distance(6, 1) == 2
    assert box.signed_distance(2, -3) == 3
    assert box.signed_distance(6, 4) == pytest.approx(math.hypot(2, 2))
    assert box.center == QPointF(2, 1)


def test_translation_keeps_size_and_style() -> None:
    style = ShapeStyle(border_px=9)
    moved = RectangleShape(1, 2, 3, 4, style=style).translated(2, -5)
    assert moved == RectangleShape(3, -3, 3, 4, style=style)


def test_labels_and_description_name_squares_and_rectangles() -> None:
    assert RectangleShape(0, 0, 3, 5).label() == "3 \u00d7 5"
    assert RectangleShape(0, 0, 3, 5).describe() == "Rectangle 3 \u00d7 5"
    assert RectangleShape(0, 0, 4, 4).describe() == "Square 4 \u00d7 4"
    assert RectangleShape.title == "Square"


@pytest.mark.parametrize("sides", [(0, 1), (1, 0), (-1, 2), (math.nan, 1), (1, math.inf)])
def test_invalid_sides_are_rejected(sides: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        RectangleShape(0, 0, *sides)


def test_oversized_or_non_finite_geometry_is_rejected() -> None:
    with pytest.raises(ValueError):
        RectangleShape(0, 0, MAX_SPAN + 1, 1)
    with pytest.raises(ValueError):
        RectangleShape(math.nan, 0, 1, 1)


def test_sample_fits_the_unit_square_for_the_tool_icon() -> None:
    outline = RectangleShape.sample().outline_bounds()
    assert outline.left() >= 0 and outline.right() <= 1 and outline.top() >= 0
    assert outline.bottom() <= 1


def test_the_default_anchor_hint_is_a_small_ring() -> None:
    image = QImage(80, 80, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.scale(40, 40)
    painter.setPen(QPen(QColor("#ffffff"), 2 / 40))
    RectangleShape.paint_anchor(painter, QPointF(1, 1), 1 / 40)
    painter.end()
    assert image.pixelColor(44, 40).alpha() > 0
    assert image.pixelColor(40, 40).alpha() == 0
    assert image.pixelColor(70, 70).alpha() == 0


@pytest.mark.parametrize("audience", list(Audience))
def test_renders_fill_square_corners_and_opacity_on_both_screens(
    session: MapSession, audience: Audience
) -> None:
    prepare(session)
    style = ShapeStyle(4, "#00ff00", "#0000ff", 40)
    add_shape(session, "r", RectangleShape(1, 1, 3, 2, style=style))
    image = render(session, audience)
    # Pixels: x 40..160 and y 40..120 at 40 px per cell, with a 4 px border centred on the edge.
    inside = image.pixelColor(100, 80)
    assert (inside.red(), inside.green()) == (0, 0)
    assert 98 <= inside.blue() <= 106
    assert image.pixelColor(38, 80).name() == "#00ff00"
    assert image.pixelColor(41, 80).name() == "#00ff00"
    assert image.pixelColor(36, 80).name() == "#000000"
    assert image.pixelColor(44, 80) == inside
    # Mitre joins keep the outer corner square.
    assert image.pixelColor(38, 38).name() == "#00ff00"
    assert image.pixelColor(161, 121).name() == "#00ff00"
    assert image.pixelColor(163, 123).name() == "#000000"


def test_border_width_is_physical_on_the_player_screen_and_visible_in_the_preview(
    session: MapSession,
) -> None:
    prepare(session)
    thin = ShapeStyle(1, "#ffffff", "#000000", 0)
    add_shape(session, "r", RectangleShape(1, 1, 3, 2, style=thin))
    # The player screen draws the real 1 px line, split over the two pixels beside the edge.
    players = render(session)
    assert players.pixelColor(39, 80).red() == pytest.approx(128, abs=8)
    # A 100 x 75 preview shows it at 1/4 scale, where 1/4 px would vanish; it keeps 1.5 px.
    preview = render(session, Audience.DM, Size(100, 75))
    assert preview.pixelColor(9, 20).red() > 150
    assert preview.pixelColor(10, 20).red() > 150


@pytest.mark.parametrize("ratio", [1.5, 2])
def test_border_keeps_its_physical_width_on_a_high_density_screen(
    session: MapSession, ratio: float
) -> None:
    prepare(session)
    style = ShapeStyle(4, "#00ff00", "#000000", 0)
    add_shape(session, "r", RectangleShape(1, 1, 3, 2, style=style))
    image = render(session, ratio=ratio)
    row = round(80 * ratio)
    green = [x for x in range(image.width()) if image.pixelColor(x, row).name() == "#00ff00"]
    # Each of the two vertical edges is 4 logical px wide, centred on x = 40 and x = 160.
    assert len(green) == round(2 * 4 * ratio)
    assert green[0] == round(38 * ratio)
    assert green[-1] == round(162 * ratio) - 1


def test_a_wide_border_shrinks_with_the_picture_in_the_preview(session: MapSession) -> None:
    prepare(session)
    style = ShapeStyle(8, "#00ff00", "#000000", 0)
    add_shape(session, "r", RectangleShape(1, 1, 3, 2, style=style))
    preview = render(session, Audience.DM, Size(200, 150))
    green = [x for x in range(200) if preview.pixelColor(x, 40).name() == "#00ff00"]
    # Half scale: the edges sit at x = 20 and x = 80, and the 8 px border becomes 4 px wide.
    assert len(green) == 8
    assert green[0] == 18 and green[-1] == 81
