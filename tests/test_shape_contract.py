"""Behaviour every shape kind must have, run against each registered kind and the toy kind."""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QTransform
from shape_support import DiamondShape, add_shape, prepare, render

from battlemap_manager.model import DisplayGeometry, MapView, Size
from battlemap_manager.overlays import Audience, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import SHAPE_TYPES, GenericShape, ShapeStyle
from battlemap_manager.tools import RESERVED_TOOLS

KINDS: list[type[GenericShape]] = [*SHAPE_TYPES.values(), DiamondShape]
EVERY_KIND = pytest.mark.parametrize("cls", KINDS, ids=[cls.__name__ for cls in KINDS])
GREEN = ShapeStyle(0, "#000000", "#00ff00", 100)
POINTS = [
    QPointF(0, 0),
    QPointF(4.2, 3.7),
    QPointF(-3.4, 8.8),
    QPointF(1e-9, -1e-9),
    QPointF(500.5, -500.5),
    QPointF(1e9, 1e9),
    QPointF(-1e9, 2.5),
]
CELL = 40  # Player pixels per cell in the prepared test map.


def typical(cls: type[GenericShape], style: ShapeStyle | None = None) -> GenericShape:
    anchor = cls.snap_anchor(QPointF(4.2, 3.7))
    return cls.from_anchor(anchor, QPointF(6.9, 5.1), style=style)


def finite(rect: QRectF) -> bool:
    return all(math.isfinite(v) for v in (rect.x(), rect.y(), rect.width(), rect.height()))


def centre_pixel(shape: GenericShape, ratio: float = 1) -> tuple[int, int]:
    return round(shape.center.x() * CELL * ratio), round(shape.center.y() * CELL * ratio)


@pytest.mark.parametrize("kind", sorted(SHAPE_TYPES))
def test_registered_kinds_describe_themselves(kind: str) -> None:
    cls = SHAPE_TYPES[kind]
    assert cls.kind == kind and kind not in RESERVED_TOOLS
    assert kind.isidentifier() and kind == kind.lower()
    assert cls.title.strip() and cls.tip.strip()
    assert len({other.kind for other in SHAPE_TYPES.values()}) == len(SHAPE_TYPES)


@EVERY_KIND
def test_sample_is_a_valid_default_styled_shape_in_the_unit_square(
    cls: type[GenericShape],
) -> None:
    sample = cls.sample()
    outline = sample.outline_bounds()
    assert type(sample) is cls and sample.style == ShapeStyle()
    assert outline.left() >= 0 and outline.right() <= 1
    assert outline.top() >= 0 and outline.bottom() <= 1
    assert sample.label().strip() and sample.describe().endswith(sample.label())


@EVERY_KIND
@pytest.mark.parametrize("point", POINTS, ids=repr)
def test_anchor_snapping_is_idempotent_and_stays_close(
    cls: type[GenericShape], point: QPointF
) -> None:
    anchor = cls.snap_anchor(point)
    assert cls.snap_anchor(anchor) == anchor
    assert abs(anchor.x() - point.x()) <= 1 and abs(anchor.y() - point.y()) <= 1


@EVERY_KIND
@pytest.mark.parametrize("pointer", POINTS, ids=repr)
@pytest.mark.parametrize("constrain", [False, True])
def test_from_anchor_is_total_deterministic_and_valid(
    cls: type[GenericShape], pointer: QPointF, constrain: bool
) -> None:
    anchor = cls.snap_anchor(QPointF(4.2, 3.7))
    shape = cls.from_anchor(anchor, pointer, constrain=constrain)
    assert type(shape) is cls
    assert shape == cls.from_anchor(anchor, pointer, constrain=constrain)
    assert finite(shape.bounds()) and shape.bounds().contains(shape.outline_bounds())
    assert math.isfinite(shape.center.x()) and math.isfinite(shape.center.y())
    assert shape.style == ShapeStyle()


@EVERY_KIND
def test_a_pointer_on_the_anchor_makes_the_smallest_shape(cls: type[GenericShape]) -> None:
    anchor = cls.snap_anchor(QPointF(4.2, 3.7))
    minimal = cls.from_anchor(anchor, anchor)
    # A pointer that drifts a hair off the anchor is still on it after snapping.
    assert cls.from_anchor(anchor, QPointF(anchor.x() + 0.01, anchor.y() - 0.01)) == minimal
    area = minimal.outline_bounds().width() * minimal.outline_bounds().height()
    assert area > 0
    for pointer in (QPointF(9, 9), QPointF(-9, 2), QPointF(1, 30), QPointF(1e9, 1e9)):
        bounds = cls.from_anchor(anchor, pointer).outline_bounds()
        assert bounds.width() * bounds.height() >= area


@EVERY_KIND
def test_the_style_passes_through_and_can_be_replaced(cls: type[GenericShape]) -> None:
    style = ShapeStyle(6, "#102030", "#405060", 70)
    shape = typical(cls, style)
    assert shape.style == style
    restyled = shape.with_style(ShapeStyle(2))
    assert type(restyled) is cls and restyled.outline_bounds() == shape.outline_bounds()
    assert restyled.style == ShapeStyle(2) and shape.style == style


@EVERY_KIND
def test_translation_moves_the_whole_shape_and_keeps_type_and_style(
    cls: type[GenericShape],
) -> None:
    shape = typical(cls, ShapeStyle(5))
    moved = shape.translated(3, -2)
    assert type(moved) is cls and moved.style == shape.style
    assert moved.center.x() == pytest.approx(shape.center.x() + 3)
    assert moved.center.y() == pytest.approx(shape.center.y() - 2)
    before, after = shape.outline_bounds(), moved.outline_bounds()
    assert after.width() == pytest.approx(before.width())
    assert after.left() == pytest.approx(before.left() + 3)
    assert shape.translated(0, 0) == shape


@EVERY_KIND
def test_signed_distance_is_negative_inside_and_positive_far_away(
    cls: type[GenericShape],
) -> None:
    shape = typical(cls)
    centre, outline = shape.center, shape.outline_bounds()
    assert shape.signed_distance(centre.x(), centre.y()) < 0
    assert shape.signed_distance(outline.right() + 5, outline.bottom() + 5) > 4
    assert shape.signed_distance(outline.left() - 5, centre.y()) > 4
    assert shape.signed_distance(centre.x(), outline.top() - 5) > 4


@EVERY_KIND
def test_hit_testing_follows_the_distance_and_the_fill(cls: type[GenericShape]) -> None:
    filled = typical(cls, ShapeStyle(3, fill_opacity=50))
    hollow = typical(cls, ShapeStyle(3, fill_opacity=0))
    centre, outline = filled.center, filled.outline_bounds()
    far = QPointF(outline.right() + 5, outline.bottom() + 5)
    assert filled.hit(centre.x(), centre.y(), tolerance=0, cell_px=CELL)
    assert not filled.hit(far.x(), far.y(), tolerance=0.1, cell_px=CELL)
    assert not hollow.hit(centre.x(), centre.y(), tolerance=0, cell_px=CELL)
    assert not hollow.hit(far.x(), far.y(), tolerance=0.1, cell_px=CELL)
    assert filled.hit(far.x(), far.y(), tolerance=100, cell_px=CELL)


@EVERY_KIND
def test_bounds_hold_the_widest_border_and_stay_finite(cls: type[GenericShape]) -> None:
    for border in (0, 1, 20):
        shape = typical(cls, ShapeStyle(border_px=border))
        assert finite(shape.bounds())
        assert shape.bounds().contains(shape.outline_bounds())
        # Half the border, in cells, at the smallest cell size (8 px).
        assert shape.bounds().left() <= shape.outline_bounds().left() - border / 2 / 8


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
@pytest.mark.parametrize("ratio", [1, 1.5, 2])
def test_draw_is_safe_for_extreme_styles_zooms_and_cell_sizes(
    cls: type[GenericShape], audience: Audience, ratio: float
) -> None:
    for cell in (8, 54.1867, 400):
        for zoom in (0.05, 1, 16):
            context = RenderContext(
                Size(4000, 3000),
                Size(300, 200),
                Size(1920, 1080),
                MapView(zoom, cell, 2000, 1500),
                DisplayGeometry(1920),
                audience,
                ratio,
            )
            image = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image)
            painter.setTransform(context.transform(Space.GRID))
            for style in (ShapeStyle(0, fill_opacity=0), ShapeStyle(20, fill_opacity=100)):
                typical(cls, style).draw(painter, context)
            painter.end()


class RecordingPainter(QPainter):
    """Remembers the transform and the outline bounds of every path it is asked to draw."""

    def __init__(self, device: QImage) -> None:
        super().__init__(device)
        self.drawn: list[tuple[QTransform, QRectF]] = []

    def drawPath(self, path: QPainterPath) -> None:
        self.drawn.append((self.transform(), path.boundingRect()))
        super().drawPath(path)


def grid_context(audience: Audience) -> RenderContext:
    return RenderContext(
        Size(4000, 3000),
        Size(300, 200),
        Size(1920, 1080),
        MapView(1, 54.1867, 2000, 1500),
        DisplayGeometry(1920),
        audience,
    )


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
def test_uncached_draw_hands_qt_the_outline_already_in_pixels(
    cls: type[GenericShape], audience: Audience, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Qt rasterizes curves several times slower under the scale of a whole cell.
    monkeypatch.setattr("battlemap_manager.shapes.base.MAX_RASTER_BYTES", 0)
    context = grid_context(audience)
    image = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
    painter = RecordingPainter(image)
    to_pixels = context.transform(Space.GRID)
    painter.setTransform(to_pixels)
    shape = typical(cls, ShapeStyle(5))
    shape.draw(painter, context)
    painter.end()
    [(transform, drawn)] = painter.drawn
    expected = to_pixels.mapRect(shape.outline_bounds())
    assert transform.isIdentity()
    assert (drawn.x(), drawn.y(), drawn.width(), drawn.height()) == pytest.approx(
        (expected.x(), expected.y(), expected.width(), expected.height())
    )


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
def test_drawing_leaves_the_painter_as_it_was(cls: type[GenericShape], audience: Audience) -> None:
    # The preview draws its ghost and outlines with the same painter right after the shape.
    context = grid_context(audience)
    image = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    to_pixels = context.transform(Space.GRID)
    painter.setTransform(to_pixels)
    painter.setPen(QColor("#123456"))
    painter.setBrush(QColor("#654321"))
    typical(cls, ShapeStyle(7, "#ffffff", "#00ff00", 50)).draw(painter, context)
    assert painter.transform() == to_pixels
    assert painter.pen().color().name() == "#123456"
    assert painter.brush().color().name() == "#654321"
    painter.end()


@EVERY_KIND
def test_the_path_and_the_signed_distance_describe_the_same_shape(
    cls: type[GenericShape],
) -> None:
    shape = typical(cls)
    path, box = shape.path(), shape.outline_bounds()
    assert not path.isEmpty()
    # The overlay culls on the outline bounds, so nothing may be drawn beyond them.
    assert box.adjusted(-1e-9, -1e-9, 1e-9, 1e-9).contains(path.boundingRect())
    checked = 0
    for i in range(-4, 25):
        for j in range(-4, 25):
            x, y = box.left() + box.width() * i / 20, box.top() + box.height() * j / 20
            distance = shape.signed_distance(x, y)
            if abs(distance) < 0.03:  # Too close to the edge for a curve approximation.
                continue
            checked += 1
            assert path.contains(QPointF(x, y)) == (distance < 0), (x, y)
    assert checked > 400


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
@pytest.mark.parametrize("ratio", [1, 1.5, 2])
def test_a_placed_shape_renders_on_both_screens(
    cls: type[GenericShape], session: MapSession, audience: Audience, ratio: float
) -> None:
    prepare(session)
    shape = typical(cls, GREEN)
    add_shape(session, "s", shape)
    image = render(session, audience, ratio=ratio)
    assert image.pixelColor(*centre_pixel(shape, ratio)).name() == "#00ff00"
    assert image.pixelColor(round(10 * ratio), round(10 * ratio)).name() == "#000000"


@EVERY_KIND
def test_the_preview_matches_the_player_screen_around_the_shape(
    cls: type[GenericShape], session: MapSession
) -> None:
    prepare(session)
    shape = typical(cls, ShapeStyle(4, "#ffffff", "#00ff00", 60))
    add_shape(session, "s", shape)
    outline = shape.outline_bounds().adjusted(-0.2, -0.2, 0.2, 0.2)
    window = QRectF(
        outline.x() * CELL, outline.y() * CELL, outline.width() * CELL, outline.height() * CELL
    ).toAlignedRect()
    # Keep clear of the preview's yellow viewport frame along the image edge.
    window = window.intersected(QRect(4, 4, 392, 292))
    assert window.width() > 20 and window.height() > 20
    assert render(session).copy(window) == render(session, Audience.DM).copy(window)


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
def test_shapes_follow_the_grid_offset(
    cls: type[GenericShape], session: MapSession, audience: Audience
) -> None:
    prepare(session)
    anchor = cls.snap_anchor(QPointF(5.2, 3.7))
    shape = cls.from_anchor(
        anchor, QPointF(6.6, 4.6), style=ShapeStyle(4, "#ffffff", "#00ff00", 60)
    )
    add_shape(session, "s", shape)
    outline = shape.outline_bounds().adjusted(-0.3, -0.3, 0.3, 0.3)
    window = QRectF(
        outline.x() * CELL, outline.y() * CELL, outline.width() * CELL, outline.height() * CELL
    ).toAlignedRect()
    plain = render(session, audience)
    session.set_grid_offset(10, 20)  # a quarter and half of a 40 px cell
    shifted = render(session, audience)
    moved = window.translated(10, 20)
    inside = QRect(4, 4, 392, 292)
    assert inside.contains(window) and inside.contains(moved)
    assert shifted.copy(moved) == plain.copy(window)
    assert shifted.copy(window) != plain.copy(window)


@EVERY_KIND
@pytest.mark.parametrize("audience", list(Audience))
def test_shapes_are_clipped_to_the_map_image(
    cls: type[GenericShape], session: MapSession, audience: Audience
) -> None:
    prepare(session)
    session.set_viewport(Size(800, 300))
    # Starting beyond the top-left corner, the shape covers the whole map and the margins.
    anchor = cls.snap_anchor(QPointF(-5, -5))
    add_shape(session, "s", cls.from_anchor(anchor, QPointF(60, 60), style=GREEN))
    image = render(session, audience, Size(800, 300))
    # The 400 x 300 map is centred, leaving black margins on both sides of it.
    assert image.pixelColor(100, 150).name() == "#000000"
    assert image.pixelColor(700, 150).name() == "#000000"
    assert image.pixelColor(400, 150).name() == "#00ff00"


@EVERY_KIND
def test_later_shapes_draw_over_earlier_ones(cls: type[GenericShape], session: MapSession) -> None:
    prepare(session)
    red = ShapeStyle(0, "#000000", "#ff0000", 100)
    blue = ShapeStyle(0, "#000000", "#0000ff", 100)
    shape = typical(cls)
    add_shape(session, "first", shape.with_style(red), order=0)
    add_shape(session, "second", shape.with_style(blue), order=1)
    assert render(session).pixelColor(*centre_pixel(shape)).name() == "#0000ff"


@EVERY_KIND
def test_shapes_stay_under_opaque_player_fog(cls: type[GenericShape], session: MapSession) -> None:
    prepare(session)
    session.set_fog(True)
    bare = {audience: render(session, audience) for audience in Audience}
    shape = typical(cls, GREEN)
    add_shape(session, "s", shape)
    assert render(session) == bare[Audience.PLAYERS]
    centre = centre_pixel(shape)
    dimmed = render(session, Audience.DM)
    assert dimmed != bare[Audience.DM] and 0 < dimmed.pixelColor(*centre).green() < 255
    session.set_fog(False)
    assert render(session).pixelColor(*centre).green() == 255
