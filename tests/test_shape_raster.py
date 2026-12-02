from __future__ import annotations

import gc
import weakref
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter, QPainterPath, QTransform
from shape_support import CELL_GEOMETRY, MAP_SIZE, DiamondShape, add_shape, prepare, render

from battlemap_manager.model import MapView
from battlemap_manager.overlays import Audience, RenderContext
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import SHAPE_TYPES, GenericShape, ShapeStyle
from battlemap_manager.shapes.base import MAX_RASTER_BYTES, MAX_RASTERS

EVERY_KIND = pytest.mark.parametrize("cls", [*SHAPE_TYPES.values(), DiamondShape])


def example(cls: type[GenericShape], border: float = 3) -> GenericShape:
    return cls.from_anchor(
        QPointF(1.5, 1.5), QPointF(3.5, 2.5), style=ShapeStyle(border, fill_opacity=45)
    )


def draw(
    shape: GenericShape,
    *,
    scale: float = 30,
    ratio: float = 1,
    dx: float = 0,
    dy: float = 0,
    audience: Audience = Audience.PLAYERS,
    turns: int = 0,
    opacity: float = 1,
    composition: QPainter.CompositionMode = QPainter.CompositionMode.CompositionMode_SourceOver,
) -> QImage:
    image = QImage(
        round(MAP_SIZE.width * ratio),
        round(MAP_SIZE.height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    image.fill(0)
    context = RenderContext(
        MAP_SIZE, MAP_SIZE, MAP_SIZE, MapView(1, 40, 200, 150), CELL_GEOMETRY, audience, ratio
    )
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ox, oy = (80, 70) if turns == 0 else (200, 150)
        transform = QTransform(scale, 0, 0, scale, ox + dx, oy + dy)
        transform.rotate(turns * 90)
        painter.setTransform(transform)
        painter.setOpacity(opacity)
        painter.setCompositionMode(composition)
        shape.draw(painter, context)
    finally:
        painter.end()
    return image


@EVERY_KIND
@pytest.mark.parametrize("ratio", [1, 1.5, 2])
@pytest.mark.parametrize("audience", list(Audience))
@pytest.mark.parametrize("border", [0, 3, 20])
@pytest.mark.parametrize("turns", range(4))
def test_rasters_match_direct_paths_at_fractional_positions(
    cls: type[GenericShape],
    ratio: float,
    audience: Audience,
    border: float,
    turns: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shape = example(cls, border)
    for x, y in ((0.0, 0.0), (0.25, -0.375), (-1.5, 2.75)):
        cached = draw(shape, ratio=ratio, dx=x, dy=y, audience=audience, turns=turns)
        with monkeypatch.context() as patch:
            patch.setattr("battlemap_manager.shapes.base.MAX_RASTER_BYTES", 0)
            direct = draw(shape, ratio=ratio, dx=x, dy=y, audience=audience, turns=turns)
        a = np.frombuffer(cached.constBits(), dtype=np.uint8).astype(np.int16)
        b = np.frombuffer(direct.constBits(), dtype=np.uint8).astype(np.int16)
        # Localizing the path may change Qt's antialiasing rounding, not its coverage.
        assert np.abs(a - b).max() <= 2


@EVERY_KIND
@pytest.mark.parametrize("ratio", [1, 1.5, 2])
@pytest.mark.parametrize("turns", range(4))
def test_repeated_frames_and_physical_pixel_pans_reuse_the_raster(
    cls: type[GenericShape], ratio: float, turns: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[QTransform] = []
    original = QPainter.drawPath

    def record(painter: QPainter, path: QPainterPath) -> None:
        calls.append(painter.transform())
        original(painter, path)

    monkeypatch.setattr(QPainter, "drawPath", record)
    shape = cls.sample().translated(1.5, 1.5)
    first = draw(shape, ratio=ratio, turns=turns)
    assert draw(shape, ratio=ratio, turns=turns) == first
    draw(shape, ratio=ratio, dx=10 / ratio, dy=-6 / ratio, turns=turns)
    assert len(calls) == 1
    assert calls[0].isIdentity()
    draw(shape, ratio=ratio, dx=0.25 / ratio, turns=turns)
    assert len(calls) == 2


@EVERY_KIND
def test_cache_is_bounded_and_large_shapes_draw_without_allocating_tiles(
    cls: type[GenericShape],
) -> None:
    shape = example(cls)
    for scale in range(10, 30):
        draw(shape, scale=scale)
        assert len(shape._rasters) <= MAX_RASTERS
        assert all(image.sizeInBytes() <= MAX_RASTER_BYTES for image in shape._rasters.values())
    assert len(shape._rasters) == MAX_RASTERS
    large = example(cls)
    draw(large, scale=400)
    assert not large._rasters


@EVERY_KIND
def test_style_and_geometry_replacements_start_with_fresh_caches(
    cls: type[GenericShape],
) -> None:
    shape = example(cls)
    original = replace(shape)
    before = draw(shape)
    assert shape._rasters and shape == original
    moved = shape.translated(1, 0)
    styled = shape.with_style(ShapeStyle(9, "#00ff00", "#0000ff", 80))
    assert not moved._rasters and not styled._rasters
    assert draw(moved) != before and draw(styled) != before
    assert draw(shape) == before


@EVERY_KIND
@pytest.mark.parametrize("opacity", [0.4, 1.0])
@pytest.mark.parametrize(
    "composition",
    [
        QPainter.CompositionMode.CompositionMode_SourceOver,
        QPainter.CompositionMode.CompositionMode_Source,
    ],
)
def test_nonstandard_compositing_bypasses_the_cache(
    cls: type[GenericShape], opacity: float, composition: QPainter.CompositionMode
) -> None:
    shape = example(cls)
    draw(shape, opacity=opacity, composition=composition)
    cacheable = opacity == 1 and composition == QPainter.CompositionMode.CompositionMode_SourceOver
    assert bool(shape._rasters) == cacheable


@EVERY_KIND
def test_closing_the_map_releases_its_shape_rasters(
    cls: type[GenericShape], session: MapSession
) -> None:
    prepare(session)
    shape = example(cls)
    reference = weakref.ref(shape)
    add_shape(session, "cached", shape)
    render(session)
    assert shape._rasters
    del shape
    session.clear()
    gc.collect()
    assert reference() is None


def test_raster_allocation_failure_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailedImage(QImage):
        def __init__(self, width: int, height: int, format: QImage.Format) -> None:
            super().__init__()

    monkeypatch.setattr("battlemap_manager.shapes.base.QImage", FailedImage)
    shape = example(DiamondShape)
    with pytest.raises(RuntimeError, match="Shape raster allocation failed"):
        draw(shape)
    assert not shape._rasters


@EVERY_KIND
def test_switching_orientations_never_reuses_a_different_orientation(
    cls: type[GenericShape], monkeypatch: pytest.MonkeyPatch
) -> None:
    shape = example(cls)
    for turns in [0, 1, 2, 3] * 3:
        cached = draw(shape, scale=20, ratio=1.5, turns=turns)
        with monkeypatch.context() as patch:
            patch.setattr("battlemap_manager.shapes.base.MAX_RASTER_BYTES", 0)
            direct = draw(shape, scale=20, ratio=1.5, turns=turns)
        a = np.frombuffer(cached.constBits(), dtype=np.uint8).astype(np.int16)
        b = np.frombuffer(direct.constBits(), dtype=np.uint8).astype(np.int16)
        assert np.abs(a - b).max() <= 2
        assert len(shape._rasters) <= MAX_RASTERS
    assert len(shape._rasters) == 4
