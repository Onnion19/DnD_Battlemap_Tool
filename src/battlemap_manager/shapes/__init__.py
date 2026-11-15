"""Shapes drawn on the shared map; see ``base`` for how to add a new kind."""

from __future__ import annotations

from .base import (
    MAX_BORDER_PX,
    SHAPE_TYPES,
    GenericShape,
    ShapeStyle,
    is_shape_tool,
    register_shape,
)
from .circle import CircleShape
from .editor import MAX_SHAPES, ShapeEditor
from .rectangle import RectangleShape

__all__ = [
    "MAX_BORDER_PX",
    "MAX_SHAPES",
    "SHAPE_TYPES",
    "CircleShape",
    "GenericShape",
    "RectangleShape",
    "ShapeEditor",
    "ShapeStyle",
    "is_shape_tool",
    "register_shape",
]
