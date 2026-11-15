from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from shape_support import add_shape, prepare, render

from battlemap_manager.overlays import Audience
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import CircleShape, ShapeStyle
from battlemap_manager.shapes.circle import MAX_RADIUS

ANCHOR = QPointF(3.2, 4.7)  # Inside cell (3, 4), whose centre is (3.5, 4.5).


def radius_for(distance: float) -> float:
    return CircleShape.from_anchor(ANCHOR, QPointF(3.5 + distance, 4.5)).radius


def test_anchor_snaps_to_the_centre_of_the_clicked_cell() -> None:
    for point in (QPointF(3, 4), QPointF(3.99, 4.01), QPointF(3.5, 4.5), QPointF(3.2, 4.7)):
        assert CircleShape.snap_anchor(point) == QPointF(3.5, 4.5)
    assert CircleShape.snap_anchor(QPointF(-0.2, -0.9)) == QPointF(-0.5, -0.5)
    assert CircleShape.snap_anchor(QPointF(4.0, 4.0)) == QPointF(4.5, 4.5)


@pytest.mark.parametrize(
    ("distance", "radius"),
    [
        (0, 0.5),
        (0.1, 0.5),
        (0.74, 0.5),
        (0.76, 1.0),
        (1.2, 1.0),
        (1.3, 1.5),
        (3.9, 4.0),
        (4.1, 4.0),
        (4.3, 4.5),
    ],
)
def test_radius_follows_the_pointer_in_half_cell_steps(distance: float, radius: float) -> None:
    assert radius_for(distance) == radius


def test_radius_uses_the_euclidean_distance_in_every_direction() -> None:
    assert CircleShape.from_anchor(ANCHOR, QPointF(3.5 + 3, 4.5 + 4)).radius == 5
    assert CircleShape.from_anchor(ANCHOR, QPointF(3.5 - 3, 4.5 - 4)).radius == 5
    assert CircleShape.from_anchor(ANCHOR, QPointF(3.5, 4.5 + 2)).radius == 2


def test_smallest_circle_fits_exactly_inside_the_anchor_cell() -> None:
    shape = CircleShape.from_anchor(ANCHOR, ANCHOR)
    assert (shape.center, shape.radius) == (QPointF(3.5, 4.5), 0.5)
    outline = shape.outline_bounds()
    assert (outline.left(), outline.top(), outline.right(), outline.bottom()) == (3, 4, 4, 5)


def test_radius_is_capped_and_total_for_any_finite_pointer() -> None:
    assert CircleShape.from_anchor(ANCHOR, QPointF(1e9, -1e9)).radius == MAX_RADIUS
    assert CircleShape.from_anchor(QPointF(1e6, 1e6), QPointF(1e6, 1e6)).radius == 0.5


def test_from_anchor_resnaps_the_anchor_and_carries_the_style() -> None:
    style = ShapeStyle(7, "#00ff00", "#0000ff", 12)
    shape = CircleShape.from_anchor(QPointF(3.9, 4.1), QPointF(5.5, 4.5), style=style)
    assert shape == CircleShape(3.5, 4.5, 2, style=style)
    assert CircleShape.from_anchor(ANCHOR, QPointF(8, 8)).style == ShapeStyle()
    # Shift has no meaning for a circle.
    far = QPointF(7.1, 6.3)
    assert CircleShape.from_anchor(ANCHOR, far, constrain=True) == CircleShape.from_anchor(
        ANCHOR, far
    )


def test_signed_distance_is_exact() -> None:
    shape = CircleShape(5.5, 5.5, 2)
    assert shape.signed_distance(5.5, 5.5) == -2
    assert shape.signed_distance(7.5, 5.5) == 0
    assert shape.signed_distance(5.5, 9.5) == 2
    assert shape.signed_distance(5.5 + 3, 5.5 + 4) == pytest.approx(3)
    assert shape.signed_distance(5.5 + math.sqrt(2), 5.5 + math.sqrt(2)) == pytest.approx(0)


def test_translation_keeps_centre_on_cell_centres_and_style() -> None:
    style = ShapeStyle(border_px=9)
    moved = CircleShape(3.5, 4.5, 2, style=style).translated(-2, 3)
    assert moved == CircleShape(1.5, 7.5, 2, style=style)
    assert moved.center == QPointF(1.5, 7.5)


def test_labels_and_description() -> None:
    assert CircleShape(0.5, 0.5, 4).label() == "\u00d8 8 (R 4)"
    assert CircleShape(0.5, 0.5, 0.5).label() == "\u00d8 1 (R 0.5)"
    assert CircleShape(0.5, 0.5, 1.5).describe() == "Circle \u00d8 3 (R 1.5)"


@pytest.mark.parametrize("radius", [0, -1, math.nan, math.inf, MAX_RADIUS + 0.5])
def test_invalid_radius_is_rejected(radius: float) -> None:
    with pytest.raises(ValueError):
        CircleShape(0.5, 0.5, radius)


@pytest.mark.parametrize("centre", [(math.nan, 0.0), (0.0, math.inf)])
def test_invalid_centre_is_rejected(centre: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        CircleShape(*centre, 1)


def test_sample_fits_the_unit_square_for_the_tool_icon() -> None:
    outline = CircleShape.sample().outline_bounds()
    assert outline.left() >= 0 and outline.right() <= 1 and outline.top() >= 0
    assert outline.bottom() <= 1


def test_anchor_hint_outlines_the_cell_and_marks_its_centre() -> None:
    image = QImage(120, 120, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.scale(40, 40)
    painter.setPen(QPen(QColor("#ffffff"), 2 / 40))
    CircleShape.paint_anchor(painter, QPointF(1.3, 1.6), 1 / 40)
    painter.end()
    assert image.pixelColor(40, 60).alpha() > 0  # Left edge of cell (1, 1).
    assert image.pixelColor(60, 79).alpha() > 0  # Bottom edge.
    assert image.pixelColor(64, 60).alpha() > 0  # Marker ring of radius 4 px at the centre.
    assert image.pixelColor(60, 60).alpha() == 0  # The ring is hollow.
    assert image.pixelColor(10, 10).alpha() == 0


@pytest.mark.parametrize("audience", list(Audience))
def test_renders_fill_border_and_opacity_on_both_screens(
    session: MapSession, audience: Audience
) -> None:
    prepare(session)
    style = ShapeStyle(4, "#00ff00", "#0000ff", 50)
    add_shape(session, "c", CircleShape(2.5, 2.5, 1, style=style))
    image = render(session, audience)
    # Cell (2, 2) is 40 px wide, so the centre is pixel (100, 100) and the radius is 40 px.
    centre = image.pixelColor(100, 100)
    assert (centre.red(), centre.green()) == (0, 0)
    assert 124 <= centre.blue() <= 132
    assert image.pixelColor(140, 100).name() == "#00ff00"
    assert image.pixelColor(100, 61).name() == "#00ff00"
    assert image.pixelColor(130, 100) == centre
    assert image.pixelColor(150, 100).name() == "#000000"
    assert image.pixelColor(100, 100 + 38).green() > 200


def test_zero_border_and_zero_fill_draw_nothing(session: MapSession) -> None:
    prepare(session)
    before = {audience: render(session, audience) for audience in Audience}
    add_shape(session, "c", CircleShape(2.5, 2.5, 1, style=ShapeStyle(0, fill_opacity=0)))
    for audience in Audience:
        assert render(session, audience) == before[audience]
