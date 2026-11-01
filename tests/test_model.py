from __future__ import annotations

from dataclasses import replace

import pytest

from battlemap_manager import model as bm

SCREEN = bm.Size(1920, 1080)
IMAGE = bm.Size(4000, 3000)


def view() -> bm.MapView:
    return bm.MapView(1, 50, 2000, 1500)


@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 2])
def test_physical_cell_uses_logical_width_once(ratio: float) -> None:
    geometry = bm.DisplayGeometry(1920 / ratio, 90)
    cell = bm.default_cell_px(geometry)
    assert cell * ratio == pytest.approx(54.1866667)
    assert cell / geometry.px_per_cm == pytest.approx(2.54)


@pytest.mark.parametrize(
    "width,cm",
    [(0, 90), (-1, 90), (1920, 5), (1920, 1001), (float("nan"), 90), (1920, float("nan"))],
)
def test_geometry_rejects_invalid(width: float, cm: float) -> None:
    with pytest.raises(ValueError):
        bm.DisplayGeometry(width, cm)


def test_cell_grid_and_zoom_parity() -> None:
    original = view()
    anchor = (700, 400)
    ox, oy = bm.image_origin(original, SCREEN)
    point = ((anchor[0] - ox) / original.zoom, (anchor[1] - oy) / original.zoom)
    zoomed = bm.zoom_at(original, 1.5, anchor, IMAGE, SCREEN)
    nx, ny = bm.image_origin(zoomed, SCREEN)
    assert (nx + point[0] * zoomed.zoom, ny + point[1] * zoomed.zoom) == pytest.approx(anchor)
    assert zoomed.cell_px == original.cell_px
    for candidate in (original, zoomed):
        lines = bm.grid_lines(candidate, IMAGE, SCREEN)
        for a, b in zip(lines.xs, lines.xs[1:], strict=False):
            assert b - a == pytest.approx(50)
    assert bm.step_zoom(original, 200, IMAGE, SCREEN).zoom == bm.MAX_ZOOM
    assert bm.step_zoom(original, -200, IMAGE, SCREEN).zoom == bm.MIN_ZOOM
    assert bm.step_cell(original, 1000).cell_px == bm.MAX_CELL_PX
    assert bm.step_cell(original, -1000).cell_px == bm.MIN_CELL_PX
    bigger = bm.step_cell(original, 1)
    assert bigger.cell_px == pytest.approx(51)
    assert bigger.center_x == original.center_x


def test_pan_grid_anchor_clamp_and_fit() -> None:
    original = view()
    moved = bm.pan(original, 17, 9, IMAGE, SCREEN)
    ox, _ = bm.image_origin(moved, SCREEN)
    assert moved.center_x == pytest.approx(original.center_x - 17)
    assert all(
        (x - ox) / 50 == pytest.approx(round((x - ox) / 50))
        for x in bm.grid_lines(moved, IMAGE, SCREEN).xs
    )
    far = bm.pan(original, 1e6, 1e6, IMAGE, SCREEN)
    assert bm.visible_rect(far, IMAGE, SCREEN)[:2] == pytest.approx((0, 0))
    far = bm.pan(original, -1e6, -1e6, IMAGE, SCREEN)
    assert bm.visible_rect(far, IMAGE, SCREEN)[2:] == pytest.approx((4000, 3000))
    fitted = bm.fit(original, IMAGE, SCREEN)
    assert bm.visible_rect(fitted, IMAGE, SCREEN) == pytest.approx((0, 0, 4000, 3000))
    small = bm.Size(400, 300)
    centered = bm.clamp_view(original, small, SCREEN)
    assert bm.pan(centered, 100, 100, small, SCREEN) == centered
    hidden = bm.toggle_grid(original)
    assert not bm.grid_lines(hidden, IMAGE, SCREEN).xs
    assert hidden.cell_px == original.cell_px


@pytest.mark.parametrize(
    "point,expected",
    [((100, 200), (100, 150)), ((100, 10), None), ((-1, 100), None), ((400, 200), None)],
)
def test_preview_letterbox(
    point: tuple[float, float], expected: tuple[float, float] | None
) -> None:
    assert bm.preview_point(*point, bm.Size(400, 300), bm.Size(400, 400)) == expected


def test_filter_and_nonfinite_center() -> None:
    assert bm.filter_maps(("tavern.png", "dungeon/CRYPT.webp"), "dungeon crypt") == (
        "dungeon/CRYPT.webp",
    )
    fixed = bm.clamp_view(replace(view(), center_x=float("nan")), IMAGE, SCREEN)
    assert fixed.center_x == 2000


def test_grid_offset_shifts_lines_by_fraction_of_cell() -> None:
    image, viewport = bm.Size(1000, 1000), bm.Size(1000, 1000)
    view = bm.MapView(1.0, 50.0, 500, 500)
    base = bm.grid_lines(view, image, viewport)
    assert base.xs[0] == 0
    moved = bm.set_grid_offset(view, 20, 35)
    assert (moved.grid_offset_x, moved.grid_offset_y) == pytest.approx((0.4, 0.7))
    lines = bm.grid_lines(moved, image, viewport)
    assert lines.xs[:2] == pytest.approx((20, 70))
    assert lines.ys[:2] == pytest.approx((35, 85))
    full = bm.set_grid_offset(view, 50, 500)
    assert (full.grid_offset_x, full.grid_offset_y) == (1.0, 1.0)
    assert bm.grid_lines(full, image, viewport).xs == pytest.approx(base.xs)
    resized = replace(moved, cell_px=100)
    assert bm.grid_lines(resized, image, viewport).xs[0] == pytest.approx(40)
    with pytest.raises(ValueError):
        bm.set_grid_offset(view, float("nan"), 0)
    assert bm.clamp_view(replace(view, grid_offset_x=-1), image, viewport).grid_offset_x == 0
