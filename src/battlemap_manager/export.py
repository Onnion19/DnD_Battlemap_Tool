"""Whole-map PNG export at the original image resolution, as the players see it."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QImageWriter, QPainter

from . import model as bm
from .overlays import Audience
from .session import MapSession
from .view import context_for, paint_layers

METRES_PER_INCH = 0.0254


def export_size(session: MapSession) -> tuple[int, int]:
    """Pixel size of the export: the original image, turned with the current rotation."""
    if session.view is None:
        raise ValueError("Prepare a map before exporting it.")
    size = bm.oriented_size(session.image, session.view.quarter_turns)
    return round(size.width), round(size.height)


def render_map_export(
    session: MapSession, grid_color: str, grid_width: float, *, include_fog: bool
) -> QImage:
    """Draws map, grid, player shapes/overlays and optionally fog over the whole map.

    The scene is painted at the player zoom onto an image whose device pixel ratio is
    ``1 / zoom``, so one map pixel becomes one output pixel while grid lines and shape
    borders keep the thickness they have on the player display relative to the map.
    Nothing in the session changes.
    """
    view = session.view
    if view is None or session.pixmap is None:
        raise ValueError("Prepare a map before exporting it.")
    if session.presentation_blocked:
        raise ValueError("The player display is blocked; prepare the map again first.")
    if include_fog and session.fog_enabled and session.fog_mask is None:
        raise ValueError("The fog is unavailable; enable fog again or export without it.")
    width, height = export_size(session)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    if image.isNull():
        raise MemoryError(f"Not enough memory for a {width} x {height} export.")
    image.fill(Qt.GlobalColor.black)
    image.setDevicePixelRatio(1 / view.zoom)
    logical = bm.Size(width * view.zoom, height * view.zoom)
    whole = replace(view, center_x=session.image.width / 2, center_y=session.image.height / 2)
    painter = QPainter(image)
    if not painter.isActive():
        raise RuntimeError("The export painter could not start.")
    try:
        painter.fillRect(QRectF(0, 0, logical.width, logical.height), Qt.GlobalColor.black)
        paint_layers(
            painter,
            session,
            context_for(session, logical, Audience.PLAYERS, 1 / view.zoom, whole),
            grid_color,
            grid_width,
            include_fog=include_fog,
        )
    finally:
        painter.end()
    image.setDevicePixelRatio(1)
    # One grid cell is one inch for viewers and printers that honour the PNG resolution.
    dots = round(view.cell_px / view.zoom / METRES_PER_INCH)
    if dots > 0:
        image.setDotsPerMeterX(dots)
        image.setDotsPerMeterY(dots)
    return image


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())


def _write_png(image: QImage, path: Path) -> None:
    writer = QImageWriter(str(path), b"png")
    written, error = writer.write(image), writer.errorString()
    del writer  # Closes the file before it is renamed or removed.
    if not written:
        raise OSError(f"Could not write the PNG: {error}")


def save_png(image: QImage, path: Path, source: Path | None = None) -> None:
    """Writes ``image`` as PNG; never overwrites ``source`` or leaves a partial file."""
    if path.suffix.lower() != ".png":
        raise ValueError("The export file name must end in .png.")
    if source is not None and _same_file(path, source):
        raise ValueError("Choose another file name; the original map is never overwritten.")
    partial = path.with_name(f"{path.name}.partial")
    try:
        _write_png(image, partial)
        os.replace(partial, path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
