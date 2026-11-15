from __future__ import annotations

import math
from dataclasses import FrozenInstanceError, dataclass
from typing import cast

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage
from shape_support import DiamondShape, add_shape, prepare, render

from battlemap_manager.model import DisplayGeometry, MapView, Size
from battlemap_manager.overlays import Audience, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import (
    SHAPE_TYPES,
    CircleShape,
    GenericShape,
    RectangleShape,
    ShapeStyle,
    is_shape_tool,
    register_shape,
)
from battlemap_manager.shapes.grid import (
    clamp_cell_delta,
    image_cells_rect,
    snap_cell_center,
    snap_intersection,
)
from battlemap_manager.tools import EDIT, FOG_TOOLS, HIDE, PAN, RESERVED_TOOLS, REVEAL, SELECT

FILLED = ShapeStyle(border_px=3, fill_opacity=60)
HOLLOW = ShapeStyle(border_px=3, fill_opacity=0)


def derive(**attributes: object) -> type[DiamondShape]:
    """A new, unregistered dataclass subclass of the toy shape with the given class attributes."""
    made = type("Derived", (DiamondShape,), attributes)
    return cast("type[DiamondShape]", dataclass(frozen=True)(made))


def test_default_style_is_valid_and_immutable() -> None:
    style = ShapeStyle()
    assert 0 <= style.border_px <= 20 and 0 <= style.fill_opacity <= 100
    with pytest.raises(FrozenInstanceError):
        style.border_px = 5  # type: ignore[misc]
    assert ShapeStyle(0, "#ABCDEF", "#000000", 0) and ShapeStyle(20, "#ffffff", "#fff000", 100)


@pytest.mark.parametrize(
    "bad",
    [
        {"border_px": -0.1},
        {"border_px": 20.5},
        {"border_px": float("nan")},
        {"border_px": float("inf")},
        {"border_px": True},
        {"border_px": "3"},
        {"border_color": "red"},
        {"border_color": "#fff"},
        {"border_color": "#12345g"},
        {"fill_color": ""},
        {"fill_color": None},
        {"fill_opacity": -1},
        {"fill_opacity": 101},
        {"fill_opacity": 50.5},
        {"fill_opacity": True},
    ],
)
def test_style_rejects_invalid_values(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ShapeStyle(**bad)  # type: ignore[arg-type]


def test_shapes_are_immutable_values_and_restyle_without_mutation() -> None:
    shape = DiamondShape(2.5, 3.5, 2, style=FILLED)
    assert shape == DiamondShape(2.5, 3.5, 2, style=FILLED)
    assert hash(shape) == hash(DiamondShape(2.5, 3.5, 2, style=FILLED))
    with pytest.raises(FrozenInstanceError):
        shape.cx = 9  # type: ignore[misc]
    restyled = shape.with_style(HOLLOW)
    assert type(restyled) is DiamondShape
    assert (restyled.cx, restyled.cy, restyled.reach) == (2.5, 3.5, 2)
    assert restyled.style == HOLLOW and shape.style == FILLED
    with pytest.raises(TypeError):
        DiamondShape(1, 1, 1, style="red")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DiamondShape(1, 1, float("nan"))
    assert shape.describe() == "Diamond reach 2"


def test_bounds_cover_geometry_and_the_widest_stroke() -> None:
    plain = DiamondShape(5.5, 5.5, 2, style=ShapeStyle(border_px=0))
    thick = plain.with_style(ShapeStyle(border_px=20))
    outline = plain.outline_bounds()
    assert plain.bounds().contains(outline)
    assert thick.bounds().contains(plain.bounds())
    # At the smallest cell size (8 px) a 20 px border is 2.5 cells wide: 1.25 each side.
    assert thick.bounds().left() <= outline.left() - 1.25
    assert all(
        v == v and abs(v) < 1e6
        for v in (thick.bounds().x(), thick.bounds().y(), thick.bounds().width())
    )


def test_hit_filled_shape_covers_inside_border_and_tolerance() -> None:
    shape = DiamondShape(5.5, 5.5, 2, style=FILLED)
    assert shape.hit(5.5, 5.5, tolerance=0, cell_px=40)
    assert shape.hit(6.5, 5.5, tolerance=0, cell_px=40)

    def beyond_edge(distance: float) -> tuple[float, float]:
        # (6.5, 6.5) is the middle of a slanted edge, whose outward normal is (1, 1) / sqrt(2).
        step = distance / math.sqrt(2)
        return 6.5 + step, 6.5 + step

    # Half the 3 px border lies outside the outline: 1.5 / 40 = 0.0375 cells.
    assert shape.hit(*beyond_edge(0.03), tolerance=0, cell_px=40)
    assert not shape.hit(*beyond_edge(0.2), tolerance=0, cell_px=40)
    assert shape.hit(*beyond_edge(0.2), tolerance=0.2, cell_px=40)
    assert not shape.hit(20, 20, tolerance=0.2, cell_px=40)


def test_hit_hollow_shape_only_answers_on_its_outline() -> None:
    shape = DiamondShape(5.5, 5.5, 2, style=HOLLOW)
    assert not shape.hit(5.5, 5.5, tolerance=0, cell_px=40)
    assert not shape.hit(6.5, 5.5, tolerance=0, cell_px=40)
    assert shape.hit(7.5, 5.5, tolerance=0, cell_px=40)
    assert shape.hit(7.5 - 0.04, 5.5, tolerance=0, cell_px=40)
    assert shape.hit(6.5, 5.5, tolerance=0.8, cell_px=40)


def test_draw_applies_fill_and_leaves_the_rest_alone(session: MapSession) -> None:
    prepare(session)
    style = ShapeStyle(border_px=0, fill_color="#00ff00", fill_opacity=100)
    add_shape(session, "d", DiamondShape(2.5, 2.5, 1, style=style))
    for audience in Audience:
        image = render(session, audience)
        assert image.pixelColor(100, 100).name() == "#00ff00"
        assert image.pixelColor(10, 10).name() == "#000000"


def test_builtin_kinds_are_registered_with_their_tool_keys() -> None:
    assert SHAPE_TYPES["circle"] is CircleShape
    assert SHAPE_TYPES["rectangle"] is RectangleShape
    assert not set(SHAPE_TYPES) & RESERVED_TOOLS


def test_register_adds_the_class_and_returns_it(
    shape_registry: dict[str, type[GenericShape]],
) -> None:
    assert register_shape(DiamondShape) is DiamondShape
    assert shape_registry["diamond"] is DiamondShape
    assert is_shape_tool("diamond")


@pytest.mark.parametrize("kind", sorted(RESERVED_TOOLS))
def test_register_rejects_reserved_tool_names(
    kind: str, shape_registry: dict[str, type[GenericShape]]
) -> None:
    before = dict(shape_registry)
    with pytest.raises(ValueError, match="reserved"):
        register_shape(derive(kind=kind))
    assert shape_registry == before


@pytest.mark.parametrize("kind", ["Diamond", "", "9lives", "two words", "dash-ed", None, 4])
def test_register_rejects_malformed_kinds(
    kind: object, shape_registry: dict[str, type[GenericShape]]
) -> None:
    before = dict(shape_registry)
    with pytest.raises(ValueError, match="kind"):
        register_shape(derive(kind=kind))
    assert shape_registry == before


def test_register_rejects_duplicates_and_blank_text(
    shape_registry: dict[str, type[GenericShape]],
) -> None:
    with pytest.raises(ValueError, match="already registered"):
        register_shape(derive(kind="circle"))
    for attribute in ("title", "tip"):
        for value in ("", "  ", None):
            with pytest.raises(ValueError, match=attribute):
                register_shape(derive(**{attribute: value}))
    assert "diamond" not in shape_registry


def test_register_requires_a_complete_frozen_dataclass(
    shape_registry: dict[str, type[GenericShape]],
) -> None:
    class Incomplete(GenericShape):
        kind = "incomplete"
        title = "Incomplete"
        tip = "Never finished."

    class Undecorated(DiamondShape):
        kind = "undecorated"

    with pytest.raises(TypeError, match="abstract"):
        register_shape(Incomplete)  # type: ignore[type-abstract]
    with pytest.raises(TypeError, match="frozen"):
        register_shape(Undecorated)
    assert not {"incomplete", "undecorated"} & set(shape_registry)


def test_shape_tool_names(shape_registry: dict[str, type[GenericShape]]) -> None:
    assert FOG_TOOLS == (HIDE, REVEAL)
    for tool in (SELECT, EDIT, "circle", "rectangle"):
        assert is_shape_tool(tool)
    for tool in (PAN, HIDE, REVEAL, "", "diamond"):
        assert not is_shape_tool(tool)
    shape_registry["diamond"] = DiamondShape
    assert is_shape_tool("diamond")


def test_snap_to_cell_centres_and_intersections() -> None:
    assert snap_cell_center(QPointF(0, 0)) == QPointF(0.5, 0.5)
    assert snap_cell_center(QPointF(0.99, 1.0)) == QPointF(0.5, 1.5)
    assert snap_cell_center(QPointF(-0.1, -1.0)) == QPointF(-0.5, -0.5)
    assert snap_cell_center(QPointF(2.5, 7.5)) == QPointF(2.5, 7.5)
    assert snap_intersection(QPointF(0.49, 0.5)) == QPointF(0, 1)
    assert snap_intersection(QPointF(1.5, 2.5)) == QPointF(2, 3)
    assert snap_intersection(QPointF(-0.5, -1.5)) == QPointF(0, -1)
    assert snap_intersection(QPointF(-0.51, 3.0)) == QPointF(-1, 3)


@pytest.mark.parametrize("audience", list(Audience))
def test_image_rect_in_cells_matches_both_transforms(audience: Audience) -> None:
    view = MapView(2, 54.1867, 1500, 1200, True, 0.3, 0.7)
    image = Size(4000, 3000)
    context = RenderContext(
        image, Size(800, 600), Size(1920, 1080), view, DisplayGeometry(1920), audience
    )
    cells = image_cells_rect(view, image)
    expected = context.image_rect()
    top_left = context.to_target(Space.GRID, cells.topLeft())
    bottom_right = context.to_target(Space.GRID, cells.bottomRight())
    assert top_left.x() == pytest.approx(expected.left())
    assert top_left.y() == pytest.approx(expected.top())
    assert bottom_right.x() == pytest.approx(expected.right())
    assert bottom_right.y() == pytest.approx(expected.bottom())


def test_clamp_cell_delta_keeps_the_centre_on_the_map() -> None:
    bounds = QRectF(-0.25, 0, 10, 8)
    centre = QPointF(4.5, 3.5)
    assert clamp_cell_delta(centre, 2, -1, bounds) == (2, -1)
    assert clamp_cell_delta(centre, 99, 99, bounds) == (5, 4)
    assert clamp_cell_delta(centre, -99, -99, bounds) == (-4, -3)
    # Already outside (a partial edge cell): it may stay or move back in, but not further out.
    outside = QPointF(-0.5, 3.5)
    assert clamp_cell_delta(outside, 0, 0, bounds) == (0, 0)
    assert clamp_cell_delta(outside, -3, 0, bounds) == (0, 0)
    assert clamp_cell_delta(outside, 3, 0, bounds) == (3, 0)


def test_the_toy_kind_renders_like_any_other(
    session: MapSession, shape_registry: dict[str, type[GenericShape]]
) -> None:
    register_shape(DiamondShape)
    prepare(session)
    add_shape(session, "d", DiamondShape(5.5, 5.5, 2, style=ShapeStyle(0, fill_opacity=100)))
    image: QImage = render(session)
    assert image.pixelColor(220, 220).name() == "#ff3b30"
