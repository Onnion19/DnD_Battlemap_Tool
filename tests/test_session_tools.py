"""Tool management on the session: availability, fallbacks and the lifecycle hooks."""

from __future__ import annotations

import pytest
from shape_support import DiamondShape, Emissions, add_shape, place, prepare

from battlemap_manager.session import MapSession
from battlemap_manager.shapes import SHAPE_TYPES, GenericShape
from battlemap_manager.tools import EDIT, HIDE, PAN, REVEAL, SELECT


def test_the_pan_tool_is_the_default_and_always_available(session: MapSession) -> None:
    assert session.tool == PAN
    assert session.tool_available(PAN)
    prepare(session, shared=False)
    assert session.tool_available(PAN)


def test_the_tool_cannot_be_assigned_directly(session: MapSession) -> None:
    with pytest.raises(AttributeError):
        session.tool = HIDE  # type: ignore[misc]


def test_fog_tools_need_fog(session: MapSession) -> None:
    prepare(session)
    assert not session.tool_available(HIDE)
    assert not session.tool_available(REVEAL)
    session.set_tool(HIDE)
    assert session.tool == PAN
    session.set_fog(True)
    assert session.tool_available(HIDE)
    assert session.tool_available(REVEAL)


def test_shape_tools_need_a_shared_map(session: MapSession) -> None:
    prepare(session, shared=False)
    for tool in ("circle", "rectangle", SELECT):
        assert not session.tool_available(tool)
        session.set_tool(tool)
        assert session.tool == PAN
    assert session.publish()
    for tool in ("circle", "rectangle", SELECT):
        assert session.tool_available(tool)


def test_edit_needs_a_selected_shape(session: MapSession) -> None:
    prepare(session)
    assert not session.tool_available(EDIT)
    session.set_tool(EDIT)
    assert session.tool == PAN
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    assert session.tool == SELECT
    assert session.tool_available(EDIT)
    session.set_tool(EDIT)
    assert session.tool == EDIT
    session.shapes.select(None)
    assert session.tool == SELECT
    assert not session.tool_available(EDIT)


def test_unknown_tools_are_unavailable_and_fall_back_to_pan(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    assert not session.tool_available("teleport")
    session.set_tool("teleport")
    assert session.tool == PAN


def test_set_tool_notifies_only_when_the_tool_changes(session: MapSession) -> None:
    prepare(session)
    changes = Emissions(session.changed)
    session.set_tool("circle")
    assert changes.count == 1
    session.set_tool("circle")
    assert changes.count == 1
    session.set_tool("teleport")
    assert (session.tool, changes.count) == (PAN, 2)


def test_a_tool_registered_later_is_available_without_other_changes(
    session: MapSession, shape_registry: dict[str, type[GenericShape]]
) -> None:
    prepare(session)
    assert not session.tool_available("diamond")
    shape_registry["diamond"] = DiamondShape
    assert session.tool_available("diamond")
    session.set_tool("diamond")
    assert session.tool == "diamond"
    assert "diamond" in SHAPE_TYPES


def test_enabling_fog_selects_reveal_and_disabling_returns_to_pan(session: MapSession) -> None:
    prepare(session)
    session.set_fog(True)
    assert session.tool == REVEAL
    session.set_tool(HIDE)
    session.set_fog(False)
    assert session.tool == PAN


def test_disabling_fog_keeps_a_shape_tool(session: MapSession) -> None:
    prepare(session)
    session.set_fog(True)
    session.set_tool("circle")
    session.set_fog(False)
    assert session.tool == "circle"


def test_enabling_fog_replaces_a_shape_tool_with_reveal(session: MapSession) -> None:
    prepare(session)
    session.set_tool("circle")
    session.set_fog(True)
    assert session.tool == REVEAL
    assert session.shapes.anchor is None


def test_blackout_drops_the_shape_tool_but_keeps_the_shapes(session: MapSession) -> None:
    prepare(session)
    identity = place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    session.set_tool("rectangle")
    session.blackout()
    assert session.tool == PAN
    assert [entry.identity for entry in session.shapes.entries] == [identity]
    assert not session.shared


def test_failure_drops_the_shape_tool_and_keeps_the_shapes(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    session.set_tool("rectangle")
    messages: list[str] = []
    session.error.connect(messages.append)
    session.fail("Boom")
    assert session.tool == PAN
    assert session.shapes.count == 1
    assert messages == ["Boom"]


def test_blackout_keeps_a_fog_tool(session: MapSession) -> None:
    prepare(session)
    session.set_fog(True)
    session.set_tool(HIDE)
    session.blackout()
    assert session.tool == HIDE


def test_a_new_map_or_closing_the_map_removes_every_shape(session: MapSession) -> None:
    prepare(session)
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    place(session, "rectangle", (1, 1), (3, 3))
    assert session.shapes.count == 2
    prepare(session)
    assert session.shapes.count == 0
    assert session.shapes.selected_id is None
    assert session.tool == PAN
    place(session, "circle", (3.5, 2.5), (5.5, 2.5))
    session.clear()
    assert session.shapes.count == 0
    assert session.overlays == ()
    assert session.shapes.selected_id is None


def test_remove_overlays_notifies_once(session: MapSession) -> None:
    prepare(session)
    for index, name in enumerate("abc"):
        add_shape(session, name, DiamondShape(2.5, 2.5, 1), index)
    changes = Emissions(session.changed)
    session.remove_overlays(["a", "c"])
    assert changes.count == 1
    assert [entry.identity for entry in session.overlays] == ["b"]
    session.remove_overlays([])
    assert changes.count == 1


def test_remove_overlays_rejects_unknown_identities_without_removing_anything(
    session: MapSession,
) -> None:
    prepare(session)
    add_shape(session, "a", DiamondShape(2.5, 2.5, 1))
    changes = Emissions(session.changed)
    with pytest.raises(KeyError, match="zzz"):
        session.remove_overlays(["a", "zzz"])
    assert [entry.identity for entry in session.overlays] == ["a"]
    assert changes.count == 0
