"""What only the DM sees while working with shapes: snap grid, marker, ghost and readout."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from shape_support import MAP_SIZE, click, place, prepare, render

from battlemap_manager.model import Size
from battlemap_manager.overlays import Audience, Space
from battlemap_manager.session import MapSession
from battlemap_manager.shapes.aids import ACCENT, paint_aids
from battlemap_manager.view import context_for, paint_scene


def new_image(size: Size, ratio: float, color: QColor | None = None) -> QImage:
    image = QImage(
        round(size.width * ratio),
        round(size.height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    image.fill(color if color is not None else QColor("black"))
    return image


def dm_view(
    session: MapSession,
    pointer: QPointF | None = None,
    *,
    size: Size = MAP_SIZE,
    ratio: float = 1.0,
) -> QImage:
    """The DM preview as ``MapPreview`` paints it: the scene, then the aids on top."""
    image = new_image(size, ratio)
    painter = QPainter(image)
    try:
        paint_scene(painter, session, size, "", Audience.DM, ratio)
        paint_aids(painter, session, context_for(session, size, Audience.DM, ratio), pointer)
    finally:
        painter.end()
    return image


def is_accent(color: QColor) -> bool:
    return color.red() < 40 and color.green() > 170 and color.blue() > 220


def accent_pixels(image: QImage) -> int:
    return sum(
        is_accent(image.pixelColor(x, y))
        for x in range(image.width())
        for y in range(image.height())
    )


def test_the_accent_is_distinct_from_the_player_viewport_frame() -> None:
    assert QColor("#00d1ff") == ACCENT
    assert is_accent(ACCENT)


def test_nothing_is_drawn_without_a_tool_or_selection(session: MapSession) -> None:
    prepare(session)
    assert accent_pixels(dm_view(session)) == 0
    assert dm_view(session).pixelColor(200, 150) == QColor("black")


def test_a_creation_tool_shows_the_snap_grid(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    image = dm_view(session)
    assert image.pixelColor(200, 150).red() > 20
    assert image.pixelColor(180, 130).red() == 0


def test_the_snap_grid_is_left_out_when_cells_would_be_a_haze(session: MapSession) -> None:
    prepare(session, Size(4000, 3000))
    session.set_tool("circle")
    image = dm_view(session)
    assert context_for(session, MAP_SIZE, Audience.DM).transform(Space.GRID).m11() < 6
    # Stay clear of the yellow frame that marks the player viewport on the preview edge.
    assert all(image.pixelColor(x, 150) == QColor("black") for x in range(8, 392, 4))


def test_the_marker_follows_the_pointer_before_and_after_the_first_click(
    session: MapSession,
) -> None:
    prepare(session)
    session.set_tool("circle")
    session.shapes.move(QPointF(3.2, 2.7))
    assert is_accent(dm_view(session).pixelColor(120, 100))
    session.shapes.move(QPointF(7.2, 5.7))
    image = dm_view(session)
    assert not is_accent(image.pixelColor(120, 100))
    assert is_accent(image.pixelColor(280, 220))
    click(session, 3.2, 2.7)
    session.shapes.move(QPointF(7.2, 5.7))
    assert is_accent(dm_view(session).pixelColor(120, 100))


def test_the_ghost_previews_the_shape_with_a_dashed_accent_outline(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    click(session, 3.5, 2.5)
    session.shapes.move(QPointF(5.5, 2.5))
    image = dm_view(session)
    assert accent_pixels(image) > 100
    inside = image.pixelColor(180, 100)
    assert inside.red() > 60 and inside.blue() < 60
    assert image.pixelColor(380, 290) == QColor("black")


def test_the_selected_shape_gets_a_solid_accent_outline(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    image = dm_view(session)
    assert is_accent(image.pixelColor(220, 100))
    assert is_accent(image.pixelColor(60, 100))
    assert is_accent(image.pixelColor(140, 20))
    session.shapes.select(None)
    assert accent_pixels(dm_view(session)) == 0


def test_aids_are_clipped_to_the_image(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (0.5, 1.5), (2.5, 1.5))
    # The 600 px wide preview shows the 400 px image at x = 100..500, so the outline, which
    # reaches (-1.5, 1.5) cells, would run into the black margin if it were not clipped.
    image = dm_view(session, size=Size(600, 300))
    assert is_accent(image.pixelColor(200, 60))
    assert not any(is_accent(image.pixelColor(x, y)) for x in range(100) for y in range(300))


def test_players_never_see_the_aids(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    session.set_tool("rectangle")
    click(session, 2, 2)
    session.shapes.move(QPointF(6, 5))
    assert accent_pixels(dm_view(session)) > 0
    assert accent_pixels(render(session, Audience.PLAYERS)) == 0
    assert accent_pixels(render(session, Audience.DM)) == 0


def test_no_aids_while_the_map_is_not_shared(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    assert accent_pixels(dm_view(session)) > 0
    session.blackout()
    assert session.shapes.selected is not None
    assert accent_pixels(dm_view(session)) == 0


def aids_on_white(session: MapSession, pointer: QPointF | None) -> QImage:
    image = new_image(MAP_SIZE, 1.0, QColor("white"))
    painter = QPainter(image)
    try:
        paint_aids(painter, session, context_for(session, MAP_SIZE, Audience.DM), pointer)
    finally:
        painter.end()
    return image


@pytest.mark.parametrize(
    ("pointer", "probe"),
    [
        (QPointF(150, 150), (167, 167)),
        (QPointF(399, 299), (398, 298)),
        (QPointF(0, 0), (17, 17)),
    ],
)
def test_the_readout_sits_by_the_pointer_and_stays_in_the_view(
    session: MapSession, pointer: QPointF, probe: tuple[int, int]
) -> None:
    prepare(session)
    session.set_tool("circle")
    click(session, 3.5, 2.5)
    session.shapes.move(QPointF(5.5, 2.5))
    assert aids_on_white(session, pointer).pixelColor(*probe).red() < 90
    assert aids_on_white(session, None).pixelColor(*probe).red() > 150


@pytest.mark.parametrize("ratio", [1.0, 1.5, 2.0])
def test_aids_line_up_with_the_scene_at_any_device_ratio(session: MapSession, ratio: float) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    image = dm_view(session, ratio=ratio)
    # The outline crosses (5.5, 2.5) cells, which is (220, 100) logical pixels.
    assert is_accent(image.pixelColor(round(220 * ratio), round(100 * ratio)))
    assert not is_accent(image.pixelColor(round(140 * ratio), round(100 * ratio)))
