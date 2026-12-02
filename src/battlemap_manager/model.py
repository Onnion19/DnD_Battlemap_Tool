"""Pure view geometry; image zoom never changes physical grid spacing."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

CM_PER_INCH = 2.54
DEFAULT_TV_WIDTH_CM = 90.0
MIN_TV_WIDTH_CM = 10.0
MAX_TV_WIDTH_CM = 1000.0
MIN_CELL_PX = 8.0
MAX_CELL_PX = 400.0
MIN_ZOOM = 0.05
MAX_ZOOM = 16.0
ZOOM_STEP = 1.1
CELL_STEP = 1.02


@dataclass(frozen=True, slots=True)
class Size:
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class DisplayGeometry:
    screen_px_width: float
    tv_width_cm: float = DEFAULT_TV_WIDTH_CM

    def __post_init__(self) -> None:
        if not math.isfinite(self.screen_px_width) or self.screen_px_width <= 0:
            raise ValueError("Screen width must be finite and positive.")
        if not MIN_TV_WIDTH_CM <= self.tv_width_cm <= MAX_TV_WIDTH_CM:
            raise ValueError("Picture width must be between 10 and 1000 cm.")

    @property
    def px_per_cm(self) -> float:
        return self.screen_px_width / self.tv_width_cm


def clamp_cell(value: float) -> float:
    return min(MAX_CELL_PX, max(MIN_CELL_PX, value))


def default_cell_px(geometry: DisplayGeometry, cell_cm: float = CM_PER_INCH) -> float:
    return clamp_cell(cell_cm * geometry.px_per_cm)


@dataclass(frozen=True, slots=True)
class MapView:
    zoom: float
    cell_px: float
    center_x: float
    center_y: float
    grid: bool = True
    # Grid phase as a fraction of one cell, so it survives cell-size changes.
    grid_offset_x: float = 0.0
    grid_offset_y: float = 0.0
    quarter_turns: int = 0

    def __post_init__(self) -> None:
        if type(self.quarter_turns) is not int or not 0 <= self.quarter_turns < 4:
            raise ValueError("Orientation must be an integer from zero to three quarter turns.")


def rotate_vector(x: float, y: float, turns: int) -> tuple[float, float]:
    """Clockwise quarter turns in downward-positive screen coordinates."""
    return ((x, y), (-y, x), (-x, -y), (y, -x))[turns % 4]


def oriented_size(size: Size, turns: int) -> Size:
    return Size(size.height, size.width) if turns % 2 else size


def clamp_offset(value: float) -> float:
    return min(1.0, max(0.0, value)) if math.isfinite(value) else 0.0


def fit_zoom(image: Size, viewport: Size, turns: int = 0) -> float:
    image = oriented_size(image, turns)
    if min(image.width, image.height) <= 0:
        return 1.0
    return min(
        MAX_ZOOM, max(MIN_ZOOM, min(viewport.width / image.width, viewport.height / image.height))
    )


def initial_view(image: Size, viewport: Size, cell_px: float) -> MapView:
    return MapView(
        fit_zoom(image, viewport), clamp_cell(cell_px), image.width / 2, image.height / 2
    )


def _clamp_axis(center: float, extent: float, visible: float, zoom: float) -> float:
    if extent * zoom <= visible:
        return extent / 2
    half = visible / (2 * zoom)
    return min(extent - half, max(half, center))


def clamp_view(view: MapView, image: Size, viewport: Size) -> MapView:
    zoom = min(MAX_ZOOM, max(MIN_ZOOM, view.zoom))
    if not math.isfinite(view.center_x) or not math.isfinite(view.center_y):
        view = replace(view, center_x=image.width / 2, center_y=image.height / 2)
    local_viewport = oriented_size(viewport, view.quarter_turns)
    return replace(
        view,
        zoom=zoom,
        cell_px=clamp_cell(view.cell_px),
        center_x=_clamp_axis(view.center_x, image.width, local_viewport.width, zoom),
        center_y=_clamp_axis(view.center_y, image.height, local_viewport.height, zoom),
        grid_offset_x=clamp_offset(view.grid_offset_x),
        grid_offset_y=clamp_offset(view.grid_offset_y),
    )


def image_origin(view: MapView, viewport: Size) -> tuple[float, float]:
    return map_to_view(view, viewport, 0, 0)


def map_to_view(view: MapView, viewport: Size, x: float, y: float) -> tuple[float, float]:
    dx, dy = rotate_vector(x - view.center_x, y - view.center_y, view.quarter_turns)
    return viewport.width / 2 + dx * view.zoom, viewport.height / 2 + dy * view.zoom


def view_to_map(view: MapView, viewport: Size, x: float, y: float) -> tuple[float, float]:
    dx, dy = rotate_vector(
        (x - viewport.width / 2) / view.zoom,
        (y - viewport.height / 2) / view.zoom,
        -view.quarter_turns,
    )
    return view.center_x + dx, view.center_y + dy


def overview_view(view: MapView, image: Size, viewport: Size, upright: bool) -> MapView:
    turns = 0 if upright else view.quarter_turns
    extent = oriented_size(image, turns)
    return replace(
        view,
        zoom=min(viewport.width / extent.width, viewport.height / extent.height),
        center_x=image.width / 2,
        center_y=image.height / 2,
        quarter_turns=turns,
    )


def image_bounds(view: MapView, image: Size, viewport: Size) -> tuple[float, float, float, float]:
    points = (map_to_view(view, viewport, x, y) for x, y in ((0, 0), (image.width, image.height)))
    a, b = points
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def visible_rect(view: MapView, image: Size, viewport: Size) -> tuple[float, float, float, float]:
    a = view_to_map(view, viewport, 0, 0)
    b = view_to_map(view, viewport, viewport.width, viewport.height)
    return (
        max(0.0, min(a[0], b[0])),
        max(0.0, min(a[1], b[1])),
        min(image.width, max(a[0], b[0])),
        min(image.height, max(a[1], b[1])),
    )


def zoom_at(
    view: MapView, factor: float, anchor: tuple[float, float], image: Size, viewport: Size
) -> MapView:
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Zoom factor must be finite and positive.")
    px, py = view_to_map(view, viewport, *anchor)
    zoom = min(MAX_ZOOM, max(MIN_ZOOM, view.zoom * factor))
    dx, dy = rotate_vector(
        (viewport.width / 2 - anchor[0]) / zoom,
        (viewport.height / 2 - anchor[1]) / zoom,
        -view.quarter_turns,
    )
    cx, cy = px + dx, py + dy
    return clamp_view(replace(view, zoom=zoom, center_x=cx, center_y=cy), image, viewport)


def step_zoom(view: MapView, steps: int, image: Size, viewport: Size) -> MapView:
    return zoom_at(
        view, ZOOM_STEP**steps, (viewport.width / 2, viewport.height / 2), image, viewport
    )


def pan(view: MapView, dx: float, dy: float, image: Size, viewport: Size) -> MapView:
    dx, dy = rotate_vector(dx, dy, -view.quarter_turns)
    return clamp_view(
        replace(
            view, center_x=view.center_x - dx / view.zoom, center_y=view.center_y - dy / view.zoom
        ),
        image,
        viewport,
    )


def center_on(view: MapView, x: float, y: float, image: Size, viewport: Size) -> MapView:
    return clamp_view(replace(view, center_x=x, center_y=y), image, viewport)


def fit(view: MapView, image: Size, viewport: Size) -> MapView:
    return replace(
        view,
        zoom=fit_zoom(image, viewport, view.quarter_turns),
        center_x=image.width / 2,
        center_y=image.height / 2,
    )


def rotate(view: MapView, steps: int, image: Size, viewport: Size) -> MapView:
    if type(steps) is not int:
        raise ValueError("Rotation steps must be an integer.")
    return clamp_view(
        replace(view, quarter_turns=(view.quarter_turns + steps) % 4), image, viewport
    )


def step_cell(view: MapView, steps: int) -> MapView:
    return replace(view, cell_px=clamp_cell(view.cell_px * CELL_STEP**steps))


def toggle_grid(view: MapView) -> MapView:
    return replace(view, grid=not view.grid)


def set_grid_offset(view: MapView, x_px: float, y_px: float) -> MapView:
    """Offsets are in logical player pixels, 0..cell_px."""
    if not (math.isfinite(x_px) and math.isfinite(y_px)):
        raise ValueError("Grid offset must be finite.")
    return replace(
        view,
        grid_offset_x=clamp_offset(x_px / view.cell_px),
        grid_offset_y=clamp_offset(y_px / view.cell_px),
    )


def grid_origin(view: MapView, viewport: Size) -> tuple[float, float]:
    ox, oy = image_origin(view, viewport)
    dx, dy = rotate_vector(
        view.grid_offset_x * view.cell_px, view.grid_offset_y * view.cell_px, view.quarter_turns
    )
    return ox + dx, oy + dy


def preview_point(x: float, y: float, image: Size, viewport: Size) -> tuple[float, float] | None:
    if min(image.width, image.height, viewport.width, viewport.height) <= 0:
        return None
    scale = min(viewport.width / image.width, viewport.height / image.height)
    px = (x - (viewport.width - image.width * scale) / 2) / scale
    py = (y - (viewport.height - image.height * scale) / 2) / scale
    return (px, py) if 0 <= px < image.width and 0 <= py < image.height else None


@dataclass(frozen=True, slots=True)
class GridLines:
    xs: tuple[float, ...]
    ys: tuple[float, ...]
    bounds: tuple[float, float, float, float]


def grid_lines(view: MapView, image: Size, viewport: Size) -> GridLines:
    il, it, ir, ib = image_bounds(view, image, viewport)
    left, top = max(0.0, il), max(0.0, it)
    right, bottom = min(viewport.width, ir), min(viewport.height, ib)
    if not view.grid or right <= left or bottom <= top:
        return GridLines((), (), (0, 0, 0, 0))

    def axis(origin: float, low: float, high: float) -> tuple[float, ...]:
        first = math.ceil((low - origin) / view.cell_px - 1e-9)
        last = math.floor((high - origin) / view.cell_px + 1e-9)
        return tuple(origin + i * view.cell_px for i in range(first, last + 1))

    gx, gy = grid_origin(view, viewport)
    return GridLines(axis(gx, left, right), axis(gy, top, bottom), (left, top, right, bottom))


def filter_maps(paths: tuple[str, ...], text: str) -> tuple[str, ...]:
    words = text.casefold().split()
    return tuple(path for path in paths if all(word in path.casefold() for word in words))
