"""Shape tools and commands on the DM toolbar."""

from __future__ import annotations

from itertools import combinations

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton
from shape_support import DiamondShape, click, place, prepare

from battlemap_manager.main_window import MainWindow
from battlemap_manager.session import MapSession
from battlemap_manager.shapes import register_shape
from battlemap_manager.tools import EDIT, PAN, SELECT
from battlemap_manager.ui.toolbar import ToolBar, tool_icon

TOOL_ORDER = ["pan", "hide", "reveal", "select", "circle", "rectangle", "edit"]
SHAPE_TOOLS = ["select", "circle", "rectangle", "edit"]


def icon_image(name: str) -> QImage:
    return tool_icon(name, QColor("black")).pixmap(QSize(64, 64), 1.0).toImage()


def show_map(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show()


def enabled(window: MainWindow, names: list[str]) -> list[str]:
    return [name for name in names if window.tool_actions[name].isEnabled()]


def test_every_tool_is_listed_in_order_with_an_icon_and_a_tooltip(window: MainWindow) -> None:
    bar = window.tool_bar
    assert list(window.tool_actions) == TOOL_ORDER
    assert bar.group.isExclusive()
    for action in window.tool_actions.values():
        assert action.isCheckable() and action.actionGroup() is bar.group
        assert not action.icon().isNull() and action.toolTip()
        button = bar.widgetForAction(action)
        assert isinstance(button, QToolButton)
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    for command in (bar.delete_action, bar.clear_action):
        assert not command.isCheckable() and command.actionGroup() is None
        assert not command.icon().isNull() and command.toolTip()
    assert "Del" in bar.delete_action.toolTip()
    assert bar.delete_action.shortcut() == QKeySequence(Qt.Key.Key_Delete)


def test_every_icon_is_drawn_and_different() -> None:
    names = [*TOOL_ORDER, "delete", "clear", "rotate_cw", "rotate_ccw"]
    images = {name: icon_image(name) for name in names}
    for name, image in images.items():
        opaque = sum(image.pixelColor(x, y).alpha() > 0 for x in range(64) for y in range(64))
        assert opaque > 100, name
    for (first, a), (second, b) in combinations(images.items(), 2):
        assert a != b, f"{first} and {second} share an icon"


def test_shape_icons_come_from_the_kind_sample() -> None:
    circle, square = icon_image("circle"), icon_image("rectangle")
    # Both fill the middle; only the square reaches the corner of its unit cell.
    assert circle.pixelColor(32, 32).alpha() > 0 and square.pixelColor(32, 32).alpha() > 0
    assert circle.pixelColor(13, 13).alpha() == 0 and square.pixelColor(13, 13).alpha() > 0


def test_an_unknown_tool_has_no_icon() -> None:
    with pytest.raises(ValueError, match="no icon"):
        tool_icon("laser", QColor("black"))


def test_shape_tools_wait_for_a_shown_map(window: MainWindow) -> None:
    bar, session = window.tool_bar, window.session
    assert not bar.isEnabled()
    window.controller.prepare("tavern.png")
    assert bar.isEnabled() and not session.shared
    assert enabled(window, TOOL_ORDER) == ["pan"]
    assert not bar.delete_action.isEnabled() and not bar.clear_action.isEnabled()
    assert window.controller.show()
    assert enabled(window, TOOL_ORDER) == ["pan", "select", "circle", "rectangle"]
    assert not bar.delete_action.isEnabled() and not bar.clear_action.isEnabled()
    window.fog_check.setChecked(True)
    assert enabled(window, TOOL_ORDER) == ["pan", "hide", "reveal", "select", "circle", "rectangle"]


def test_a_placed_shape_enables_edit_delete_and_remove_all(window: MainWindow) -> None:
    show_map(window)
    bar, session = window.tool_bar, window.session
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    assert session.tool == SELECT and window.tool_actions[SELECT].isChecked()
    assert window.tool_actions[EDIT].isEnabled()
    assert bar.delete_action.isEnabled() and bar.clear_action.isEnabled()
    session.shapes.select(None)
    assert not window.tool_actions[EDIT].isEnabled() and not bar.delete_action.isEnabled()
    assert bar.clear_action.isEnabled()
    session.shapes.select("shape-1")
    assert window.tool_actions[EDIT].isEnabled() and bar.delete_action.isEnabled()


def test_choosing_a_tool_checks_it_alone_and_gives_the_preview_the_keys(
    window: MainWindow,
) -> None:
    show_map(window)
    window.tool_actions["circle"].trigger()
    assert window.session.tool == "circle"
    checked = [name for name, action in window.tool_actions.items() if action.isChecked()]
    assert checked == ["circle"]
    assert window.focusWidget() is window.preview
    window.tool_actions["rectangle"].trigger()
    assert [n for n, a in window.tool_actions.items() if a.isChecked()] == ["rectangle"]
    window.tool_actions["pan"].trigger()
    assert window.session.tool == PAN and window.tool_actions["pan"].isChecked()


def test_a_tool_that_cannot_be_used_falls_back_to_pan(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.tool_actions["circle"].trigger()
    assert window.session.tool == PAN
    assert [n for n, a in window.tool_actions.items() if a.isChecked()] == ["pan"]


def test_edit_starts_from_the_selected_shape(window: MainWindow) -> None:
    show_map(window)
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    window.tool_actions[EDIT].trigger()
    assert window.session.tool == EDIT and window.tool_actions[EDIT].isChecked()
    assert window.session.shapes.kind is not None
    assert window.session.shapes.kind.kind == "circle"


def test_the_delete_button_removes_only_the_selected_shape(window: MainWindow) -> None:
    show_map(window)
    session = window.session
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (8, 6), (10, 8))
    assert session.shapes.count == 2
    window.tool_bar.delete_action.trigger()
    assert session.shapes.count == 1 and session.shapes.selected_id is None
    assert not window.tool_bar.delete_action.isEnabled()
    assert window.tool_bar.clear_action.isEnabled()


def test_the_remove_all_button_clears_every_shape(window: MainWindow) -> None:
    show_map(window)
    session = window.session
    place(session, "circle", (3.5, 2.5), (4.5, 2.5))
    place(session, "rectangle", (8, 6), (10, 8))
    session.set_tool("circle")
    click(session, 5.5, 5.5)
    assert session.shapes.pending
    window.tool_bar.clear_action.trigger()
    assert session.shapes.count == 0 and not session.shapes.pending
    assert not window.tool_bar.clear_action.isEnabled()
    assert not window.tool_actions[EDIT].isEnabled()


def test_losing_the_screen_disables_the_shape_tools_again(window: MainWindow) -> None:
    show_map(window)
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    window.controller.suspend()
    assert enabled(window, TOOL_ORDER) == ["pan"]
    assert window.tool_actions["pan"].isChecked()
    assert not window.tool_bar.delete_action.isEnabled()
    assert not window.tool_bar.clear_action.isEnabled()
    assert window.controller.show()
    assert window.tool_bar.clear_action.isEnabled()


def test_the_ruler_has_no_shape_tools(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show_ruler()
    assert not window.tool_bar.isEnabled()


def test_del_deletes_the_selection_even_when_the_preview_is_not_focused(
    window: MainWindow,
) -> None:
    show_map(window)
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    window.show_button.setFocus()
    QTest.keyClick(window.show_button, Qt.Key.Key_Delete)
    assert window.session.shapes.count == 0


def test_del_keeps_editing_text_instead_of_deleting_shapes(window: MainWindow) -> None:
    show_map(window)
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    edit = window.filter_edit
    edit.setText("abc")
    edit.setCursorPosition(1)
    edit.setFocus()
    QTest.keyClick(edit, Qt.Key.Key_Delete)
    assert edit.text() == "ac"
    assert window.session.shapes.count == 1


def test_del_does_nothing_without_a_selection(window: MainWindow) -> None:
    show_map(window)
    place(window.session, "circle", (3.5, 2.5), (4.5, 2.5))
    window.session.shapes.select(None)
    window.show_button.setFocus()
    QTest.keyClick(window.show_button, Qt.Key.Key_Delete)
    assert window.session.shapes.count == 1


def test_a_toolbar_built_after_registering_a_kind_gets_its_button(
    session: MapSession, shape_registry: dict[str, type]
) -> None:
    register_shape(DiamondShape)
    prepare(session)
    bar = ToolBar(session)
    bar.sync(True)
    assert list(bar.actions_by_tool) == [
        "pan",
        "hide",
        "reveal",
        "select",
        "circle",
        "rectangle",
        "diamond",
        "edit",
    ]
    diamond = bar.actions_by_tool["diamond"]
    assert diamond.isEnabled() and not diamond.icon().isNull()
    assert diamond.text() == "Diamond" and DiamondShape.tip in diamond.toolTip()
    diamond.trigger()
    assert session.tool == "diamond" and diamond.isChecked()
    assert icon_image("diamond") != icon_image("circle")
