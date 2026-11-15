from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from battlemap_manager.main_window import MainWindow
from battlemap_manager.settings import MemoryStore
from battlemap_manager.ui.widgets import CollapsibleSection

TITLES = {
    "maps": "Maps folder",
    "fog": "Transient fog of war",
    "shapes": "Shapes",
}


def in_view(window: MainWindow, widget: QWidget) -> bool:
    viewport = window.controls_scroll.viewport()
    top = widget.mapTo(viewport, QPoint()).y()
    return widget.isVisible() and top >= 0 and top + widget.height() <= viewport.height()


def test_every_panel_sits_under_a_header_with_its_title(window: MainWindow) -> None:
    assert list(window.sections) == ["maps", "display", "grid", "fog", "shapes"]
    for name, section in window.sections.items():
        assert isinstance(section, CollapsibleSection)
        assert section.expanded and section.panel.isVisible()
        assert section.header.text() and section.panel.title() == ""
        assert section.header.arrowType() == Qt.ArrowType.DownArrow
        if name in TITLES:
            assert section.header.text() == TITLES[name]


def test_clicking_the_header_collapses_and_expands_the_panel(
    window: MainWindow, app: QApplication
) -> None:
    section = window.sections["fog"]
    expanded_height = section.sizeHint().height()
    QTest.mouseClick(section.header, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert not section.expanded and not section.panel.isVisible()
    assert section.header.isVisible()
    assert section.header.arrowType() == Qt.ArrowType.RightArrow
    assert section.sizeHint().height() < expanded_height
    assert window.settings.collapsed_panels() == {"fog"}
    QTest.mouseClick(section.header, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert section.expanded and section.panel.isVisible()
    assert window.settings.collapsed_panels() == set()


def test_disabled_panels_can_still_be_collapsed(window: MainWindow) -> None:
    assert window.session.view is None and not window.fog_panel.isEnabled()
    section = window.sections["fog"]
    assert section.header.isEnabled()
    section.header.click()
    assert not section.expanded


def test_menu_expands_and_collapses_all(window: MainWindow) -> None:
    assert window.collapse_all_action.text() == "Collapse all panels"
    window.collapse_all_action.trigger()
    assert not any(section.expanded for section in window.sections.values())
    assert window.settings.collapsed_panels() == set(window.sections)
    window.expand_all_action.trigger()
    assert all(section.expanded for section in window.sections.values())
    assert window.settings.collapsed_panels() == set()


def test_collapsed_panels_are_restored_on_start(app: QApplication) -> None:
    store = MemoryStore()
    store.set("collapsed_panels", "fog,shapes,unknown")
    window = MainWindow(store, restore=True)
    try:
        collapsed = {name for name, s in window.sections.items() if not s.expanded}
        assert collapsed == {"fog", "shapes"}
    finally:
        window.close()
        app.processEvents()


def test_reveal_expands_a_collapsed_panel(window: MainWindow, app: QApplication) -> None:
    window.set_all_sections(False)
    app.processEvents()
    assert window.reveal(window.fog_panel.dm_opacity_field)
    assert window.sections["fog"].expanded
    assert in_view(window, window.fog_panel.dm_opacity_field)


@pytest.fixture
def shown(window: MainWindow) -> MainWindow:
    window.settings.set("screen", "window")
    assert window.controller.prepare("tavern.png")
    assert window.controller.show()
    return window


def test_choosing_a_shape_tool_respects_a_collapsed_shapes_panel(
    shown: MainWindow, app: QApplication
) -> None:
    section = shown.sections["shapes"]
    section.set_expanded(False)
    app.processEvents()
    shown.controls_scroll.verticalScrollBar().setValue(0)
    shown.session.set_tool("circle")
    assert not section.expanded
    assert in_view(shown, section.header)
