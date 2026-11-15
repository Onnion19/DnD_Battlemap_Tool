"""Shape authoring: place, select, move, restyle, edit and delete grid-anchored shapes.

The editor speaks only the ``GenericShape`` contract and finds creation tools in
``SHAPE_TYPES``, so a new kind needs no change here. Shapes are ordinary overlays in
``session.overlays``, which stay the single source of truth; the editor only adds the selection,
the default style and the half-finished interaction (a placed anchor or a drag).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPointF, Signal

from ..overlays import Audience, Overlay, Space
from ..tools import EDIT, SELECT
from .base import SHAPE_TYPES, GenericShape, ShapeStyle, is_shape_tool
from .grid import clamp_cell_delta, image_cells_rect

if TYPE_CHECKING:
    from ..session import MapSession

MAX_SHAPES = 100
IDENTITY_PREFIX = "shape-"


def shape_of(entry: Overlay) -> GenericShape | None:
    drawable = entry.drawable
    return drawable if isinstance(drawable, GenericShape) else None


def _finite(point: QPointF) -> bool:
    return math.isfinite(point.x()) and math.isfinite(point.y())


@dataclass(frozen=True, slots=True)
class _Move:
    identity: str
    origin: QPointF
    start: GenericShape


class ShapeEditor(QObject):
    # The selection, the default style or the pending shape changed.
    changed = Signal()
    # Only the pointer-driven DM aids (hover marker, live ghost) changed; players never see them.
    aids_changed = Signal()

    def __init__(self, session: MapSession) -> None:
        super().__init__(session)
        self._session = session
        self._style = ShapeStyle()
        self._counter = 0
        self._selected: str | None = None
        self._anchor: QPointF | None = None
        self._pointer: QPointF | None = None
        self._hover: QPointF | None = None
        self._pressed = False
        self._constrain = False
        self._move: _Move | None = None

    # The shapes. They are overlays, so the session stays the one source of truth.

    @property
    def entries(self) -> tuple[Overlay, ...]:
        """The shape overlays from back to front."""
        found = (entry for entry in self._session.overlays if shape_of(entry) is not None)
        return tuple(sorted(found, key=lambda entry: entry.order))

    @property
    def shapes(self) -> tuple[GenericShape, ...]:
        return tuple(shape for entry in self.entries if (shape := shape_of(entry)) is not None)

    @property
    def count(self) -> int:
        return len(self.entries)

    def _entry(self, identity: str | None) -> Overlay | None:
        if identity is None:
            return None
        return next(
            (
                entry
                for entry in self._session.overlays
                if entry.identity == identity and shape_of(entry) is not None
            ),
            None,
        )

    @property
    def selected_id(self) -> str | None:
        entry = self._entry(self._selected)
        return entry.identity if entry is not None else None

    @property
    def selected(self) -> GenericShape | None:
        entry = self._entry(self._selected)
        return shape_of(entry) if entry is not None else None

    @property
    def style(self) -> ShapeStyle:
        """The selected shape's style, or else the style the next shape starts with."""
        shape = self.selected
        return shape.style if shape is not None else self._style

    # What the DM preview shows besides the shapes themselves.

    @property
    def kind(self) -> type[GenericShape] | None:
        """The kind the active tool places, or re-places when editing."""
        if self._session.tool == EDIT:
            shape = self.selected
            return type(shape) if shape is not None else None
        return SHAPE_TYPES.get(self._session.tool)

    @property
    def anchor(self) -> QPointF | None:
        return self._anchor

    @property
    def hover(self) -> QPointF | None:
        """Where a first click under the pointer would anchor; shown before one is placed."""
        return self._hover

    @property
    def ghost(self) -> GenericShape | None:
        """The shape the next click would place, from the anchor to the pointer."""
        kind = self.kind
        if kind is None or self._anchor is None or self._pointer is None:
            return None
        return kind.from_anchor(
            self._anchor, self._pointer, constrain=self._constrain, style=self.style
        )

    @property
    def pending(self) -> bool:
        return self._anchor is not None or self._move is not None

    def allows(self, tool: str) -> bool:
        """Whether the editor can run a shape tool; edit needs a selected shape to reshape."""
        return self.selected is not None if tool == EDIT else is_shape_tool(tool)

    # Session hooks.

    def tool_changed(self, tool: str) -> None:
        """A new tool abandons the pending shape; a creation tool starts without a selection."""
        self._cancel_pending()
        if tool in SHAPE_TYPES:
            self._selected = None

    def reset(self) -> None:
        """A new map or no map: every shape went with the overlays."""
        self._cancel_pending()
        self._selected = None
        self._counter = 0

    def _cancel_pending(self) -> None:
        self._anchor = self._hover = None
        self._pressed = False
        self._move = None

    # Pointer input, in grid units. ``tolerance`` is the click slop in cells.

    def _live(self, point: QPointF) -> bool:
        session = self._session
        return (
            session.shared
            and session.view is not None
            and is_shape_tool(session.tool)
            and _finite(point)
        )

    def _inside(self, point: QPointF) -> bool:
        view = self._session.view
        return view is not None and image_cells_rect(view, self._session.image).contains(point)

    def hit_test(self, point: QPointF, tolerance: float) -> str | None:
        """The identity of the topmost shape under a point, if any."""
        view = self._session.view
        if view is None or not _finite(point):
            return None
        for entry in reversed(self.entries):
            shape = shape_of(entry)
            if shape is not None and shape.hit(
                point.x(), point.y(), tolerance=tolerance, cell_px=view.cell_px
            ):
                return entry.identity
        return None

    def press(self, point: QPointF, *, tolerance: float, constrain: bool = False) -> None:
        if not self._live(point):
            return
        self._pointer, self._constrain = point, constrain
        session = self._session
        if session.tool == SELECT:
            self._press_select(point, tolerance)
            return
        kind = self.kind
        if kind is None:
            session.set_tool(SELECT)
        elif self._anchor is not None:
            self._place(point)
        elif self._inside(point) and self._has_room():
            self._anchor, self._pressed, self._hover = kind.snap_anchor(point), True, None
            self.changed.emit()

    def _press_select(self, point: QPointF, tolerance: float) -> None:
        identity = self.hit_test(point, tolerance)
        self._select(identity)
        entry = self._entry(identity)
        shape = shape_of(entry) if entry is not None else None
        if entry is not None and shape is not None:
            self._move = _Move(entry.identity, point, shape)
        else:
            self._move = None

    def move(self, point: QPointF, *, constrain: bool = False) -> None:
        if not self._live(point):
            return
        self._pointer, self._constrain = point, constrain
        if self._move is not None:
            self._drag(point)
        elif self._anchor is not None:
            self.aids_changed.emit()
        elif (kind := self.kind) is not None:
            hover = kind.snap_anchor(point) if self._inside(point) else None
            if hover != self._hover:
                self._hover = hover
                self.aids_changed.emit()

    def release(self, point: QPointF) -> None:
        """Ending a press-drag places the shape; a plain click leaves the anchor for click-click."""
        self._move = None
        pressed, self._pressed = self._pressed, False
        kind, anchor = self.kind, self._anchor
        if not pressed or kind is None or anchor is None or not self._live(point):
            return
        style = self.style
        reached = kind.from_anchor(anchor, point, constrain=self._constrain, style=style)
        smallest = kind.from_anchor(anchor, anchor, constrain=self._constrain, style=style)
        if reached != smallest:
            self._place(point)

    def leave(self) -> None:
        """The pointer left the preview: drop the hover marker."""
        if self._hover is not None:
            self._hover = None
            self.aids_changed.emit()

    def set_constrain(self, constrain: bool) -> None:
        """Shift pressed or released, which reshapes the ghost without a pointer move."""
        if constrain != self._constrain:
            self._constrain = constrain
            if self._anchor is not None:
                self.aids_changed.emit()

    def _has_room(self) -> bool:
        if self._session.tool == EDIT or self.count < MAX_SHAPES:
            return True
        self._session.error.emit(f"A map holds at most {MAX_SHAPES} shapes. Delete some first.")
        return False

    def _place(self, point: QPointF) -> None:
        session = self._session
        kind, anchor = self.kind, self._anchor
        if kind is None or anchor is None or not self._has_room():
            return
        shape = kind.from_anchor(anchor, point, constrain=self._constrain, style=self.style)
        if session.tool == EDIT:
            entry = self._entry(self._selected)
            session.set_tool(SELECT)
            if entry is not None:
                session.update_overlay(replace(entry, drawable=shape))
        else:
            self._counter += 1
            identity = f"{IDENTITY_PREFIX}{self._counter}"
            order = max((entry.order for entry in self.entries), default=-1) + 1
            self._selected = identity
            session.set_tool(SELECT)
            session.add_overlay(Overlay(identity, shape, Space.GRID, Audience.PLAYERS, order))
        self.changed.emit()

    def _drag(self, point: QPointF) -> None:
        session, move, view = self._session, self._move, self._session.view
        entry = self._entry(move.identity) if move is not None else None
        if move is None or entry is None or view is None:
            self._move = None
            return
        # Whole cells only, so a shape keeps the alignment it was placed with.
        dx = math.floor(point.x() - move.origin.x() + 0.5)
        dy = math.floor(point.y() - move.origin.y() + 0.5)
        dx, dy = clamp_cell_delta(move.start.center, dx, dy, image_cells_rect(view, session.image))
        moved = move.start.translated(dx, dy)
        if moved != shape_of(entry):
            session.update_overlay(replace(entry, drawable=moved))

    # Commands.

    def select(self, identity: str | None) -> None:
        if identity is not None and self._entry(identity) is None:
            raise KeyError(identity)
        self._select(identity)

    def _select(self, identity: str | None) -> None:
        if identity == self.selected_id:
            return
        self._selected = identity
        if self._session.tool == EDIT:
            self._session.set_tool(SELECT)
        self.changed.emit()

    def set_style(self, style: ShapeStyle) -> None:
        """Restyle the selected shape and make this look the default for the next shapes."""
        self._style = style
        entry = self._entry(self._selected)
        shape = shape_of(entry) if entry is not None else None
        if entry is not None and shape is not None and shape.style != style:
            self._session.update_overlay(replace(entry, drawable=shape.with_style(style)))
        self.changed.emit()

    def delete_selected(self) -> bool:
        entry = self._entry(self._selected)
        if entry is None:
            return False
        if self._session.tool == EDIT:
            self._session.set_tool(SELECT)
        self._cancel_pending()
        self._selected = None
        self._session.remove_overlay(entry.identity)
        self.changed.emit()
        return True

    def remove_all(self) -> int:
        entries = self.entries
        if not entries:
            return 0
        if self._session.tool == EDIT:
            self._session.set_tool(SELECT)
        self._cancel_pending()
        self._selected = None
        self._session.remove_overlays(entry.identity for entry in entries)
        self.changed.emit()
        return len(entries)

    def cancel(self) -> bool:
        """Esc: undo a drag or drop a pending shape, then leave the tool, then deselect."""
        session = self._session
        move = self._move
        if move is not None:
            self._move = None
            entry = self._entry(move.identity)
            if entry is not None and shape_of(entry) != move.start:
                session.update_overlay(replace(entry, drawable=move.start))
            return True
        if self._anchor is not None:
            self._cancel_pending()
            self.changed.emit()
            return True
        if is_shape_tool(session.tool) and session.tool != SELECT:
            session.set_tool(SELECT)
            return True
        if self.selected_id is not None:
            self._select(None)
            return True
        return False
