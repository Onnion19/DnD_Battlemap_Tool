"""Target-opacity capsule strokes, vectorized one row at a time to bound scratch memory."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage


def paint_opacity(
    mask: QImage,
    start: tuple[float, float],
    end: tuple[float, float],
    diameter: float,
    inner_radius: float,
    target_percent: int,
    *,
    reveal: bool,
    outer_percent: int | None = None,
) -> None:
    """Hard core at ``target_percent`` inside ``inner_radius``; between the radii the
    change rises with smoothstep from none at the outer edge to ``outer_percent``."""
    radius = diameter / 2
    left = max(0, math.floor(min(start[0], end[0]) - radius))
    right = min(mask.width(), math.ceil(max(start[0], end[0]) + radius))
    top = max(0, math.floor(min(start[1], end[1]) - radius))
    bottom = min(mask.height(), math.ceil(max(start[1], end[1]) + radius))
    if left >= right or top >= bottom:
        return
    pixels = np.ndarray(
        (mask.height(), mask.width()),
        dtype=np.uint32,
        buffer=mask.bits(),
        strides=(mask.bytesPerLine(), 4),
    )
    xs = np.arange(left, right, dtype=np.float64) + 0.5
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    target = round(target_percent * 255 / 100)
    outer_target = target if outer_percent is None else round(outer_percent * 255 / 100)
    inner = inner_radius
    for y in range(top, bottom):
        if length_squared:
            along = np.clip(
                ((xs - start[0]) * dx + (y + 0.5 - start[1]) * dy) / length_squared, 0, 1
            )
            distance = np.hypot(xs - (start[0] + along * dx), y + 0.5 - (start[1] + along * dy))
        else:
            distance = np.hypot(xs - start[0], y + 0.5 - start[1])
        if inner == radius:
            coverage = (distance < radius).astype(np.float64)
        else:
            coverage = np.clip((radius - distance) / (radius - inner), 0, 1)
            coverage = coverage * coverage * (3 - 2 * coverage)
        row = pixels[y, left:right]
        old = row >> 24
        # Combine distance profiles, not repeated alpha blends: overlap must not erode feathering.
        band = 255 - (255 - outer_target) * coverage if reveal else outer_target * coverage
        profile = np.rint(np.where(distance < inner, target, band)).astype(np.uint32)
        alpha = np.minimum(old, profile) if reveal else np.maximum(old, profile)
        row[:] = alpha << 24
