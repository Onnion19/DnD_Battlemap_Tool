from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator, QWidget
from shape_support import DiamondShape, click, place

from battlemap_manager.main_window import TUTORIAL_DONE, MainWindow
from battlemap_manager.session import MapSession
from battlemap_manager.settings import MemoryStore
from battlemap_manager.shapes import register_shape
from battlemap_manager.ui.library_panel import ROLE
from battlemap_manager.ui.tutorial import Tutorial, visible_rect


def center(widget: QWidget, window: MainWindow) -> QPoint:
    return visible_rect(widget, window).center()


def step_index(tutorial: Tutorial, title: str) -> int:
    return next(i for i, step in enumerate(tutorial.steps) if step.title == title)


def test_rotation_step_waits_and_preview_mode_does_not_rotate_players(
    window: MainWindow, app: QApplication
) -> None:
    window.controller.prepare("tavern.png")
    tutorial = window.start_tutorial()
    tutorial.go(step_index(tutorial, "Rotate the map"))
    assert not tutorial.next_button.isEnabled()
    window.tool_bar.rotate_cw_action.trigger()
    tutorial.poll()
    assert tutorial.next_button.isEnabled()
    view = window.session.view
    tutorial.go(step_index(tutorial, "DM preview orientation"))
    app.processEvents()
    assert tutorial.holes
    window.presentation_panel.upright_check.click()
    assert window.session.view is view and not window.session.dm_preview_upright
    tutorial.finish()


def select_map(window: MainWindow, path: str) -> None:
    iterator = QTreeWidgetItemIterator(window.tree)
    while (item := iterator.value()) is not None:
        if item.data(0, ROLE) == path:
            window.tree.setCurrentItem(item)
            return
        iterator += 1
    raise AssertionError(path)


def test_first_run_starts_once_and_replay_is_in_help_menu(
    window: MainWindow, app: QApplication
) -> None:
    assert window.tutorial is None
    assert window.tutorial_action in window.help_menu.actions()
    assert window.start_tutorial_if_new()
    tutorial = window.tutorial
    assert tutorial is not None and tutorial.isVisible()
    assert tutorial.geometry() == window.rect()
    tutorial.exit_button.click()
    app.processEvents()
    assert window.tutorial is None and window.settings.get(TUTORIAL_DONE) == "1"
    assert not window.start_tutorial_if_new()
    window.tutorial_action.trigger()
    assert window.tutorial is not None and window.tutorial.index == 0
    window.tutorial.finish()


def test_window_without_restore_never_starts_tour(app: QApplication) -> None:
    window = MainWindow(MemoryStore(), restore=False)
    window.show()
    app.processEvents()
    assert window.tutorial is None
    window.close()


def test_steps_wait_for_the_users_action_and_spotlight_target(
    window: MainWindow, app: QApplication
) -> None:
    tutorial = window.start_tutorial()
    assert tutorial.next_button.isEnabled()  # welcome is informational
    tutorial.next_button.click()
    # The folder was already chosen, so this step is immediately done.
    assert tutorial.step.title == "Choose your maps folder" and tutorial.completed
    tutorial.next_button.click()

    assert tutorial.step.title == "Find a map"
    assert not tutorial.next_button.isEnabled() and tutorial.skip_button.isVisibleTo(tutorial)
    assert "Waiting" in tutorial.status.text()
    select_map(window, "tavern.png")
    tutorial.poll()
    assert tutorial.next_button.isEnabled() and "Done" in tutorial.status.text()
    tutorial.next_button.click()

    assert tutorial.step.title == "Prepare it privately"
    mask = tutorial.mask()
    button = center(window.prepare_button, window)
    assert not mask.contains(button), "highlighted control must stay clickable"
    assert mask.contains(center(window.fog_check, window)), "other controls are blocked"
    assert mask.contains(tutorial.callout.geometry().center())
    assert not any(tutorial.callout.geometry().intersects(hole) for hole in tutorial.holes)
    assert not tutorial.next_button.isEnabled()
    window.prepare_button.click()
    tutorial.poll()
    assert window.session.path == "tavern.png" and tutorial.next_button.isEnabled()
    tutorial.finish()


def test_blocked_steps_and_navigation(window: MainWindow, app: QApplication) -> None:
    window.controller.prepare("tavern.png")
    tutorial = window.start_tutorial()
    tutorial.go(step_index(tutorial, "Calibration ruler"))
    assert tutorial.mask().contains(center(window.display_panel.ruler_button, window))
    assert tutorial.holes and "Look only" in tutorial.status.text()
    assert tutorial.next_button.isEnabled()
    index = tutorial.index
    tutorial.back_button.click()
    assert tutorial.index == index - 1
    tutorial.go(step_index(tutorial, "Fog of war"))
    assert not tutorial.next_button.isEnabled()
    tutorial.skip_button.click()
    assert tutorial.step.title == "Brush: remove fog"
    tutorial.go(0)
    assert not tutorial.back_button.isEnabled()
    tutorial.go(len(tutorial.steps) - 1)
    assert tutorial.next_button.text() == "Finish"
    tutorial.next_button.click()
    app.processEvents()
    assert window.tutorial is None and window.settings.get(TUTORIAL_DONE) == "1"


def test_fog_painting_steps_detect_strokes_and_right_drag(
    window: MainWindow, app: QApplication
) -> None:
    window.controller.prepare("tavern.png")
    tutorial = window.start_tutorial()
    tutorial.go(step_index(tutorial, "Fog of war"))
    window.fog_check.click()
    tutorial.poll()
    assert tutorial.completed

    tutorial.go(step_index(tutorial, "Brush: remove fog"))
    assert len(tutorial.holes) == 1
    window.tool_actions["reveal"].trigger()
    tutorial.poll()
    assert tutorial.completed

    tutorial.go(step_index(tutorial, "Reveal an area"))
    assert not tutorial.completed
    window.session.paint_fog((100, 100), (200, 100), 80, reveal=True)
    tutorial.poll()
    assert tutorial.completed

    tutorial.go(step_index(tutorial, "Brush: add fog"))
    window.session.paint_fog((100, 100), (200, 100), 80, reveal=False)
    tutorial.poll()
    assert not tutorial.completed, "painting must use the Add fog tool"
    window.tool_actions["hide"].trigger()
    window.session.paint_fog((100, 100), (200, 100), 80, reveal=False)
    tutorial.poll()
    assert tutorial.completed

    tutorial.go(step_index(tutorial, "Right-drag always pans"))
    window.session.zoom(3)
    tutorial.go(tutorial.index)
    view = window.session.view
    assert view is not None
    window.session.center_on(view.center_x + 50, view.center_y + 50)
    tutorial.poll()
    assert tutorial.completed
    tutorial.finish()


def test_every_step_targets_visible_controls(
    window: MainWindow, app: QApplication, maps: Path
) -> None:
    window.controller.prepare("tavern.png")
    tutorial = window.start_tutorial()
    bounds = window.rect()
    for index, step in enumerate(tutorial.steps):
        tutorial.go(index)
        app.processEvents()
        tutorial.poll()
        callout = tutorial.callout.geometry()
        assert bounds.contains(callout), step.title
        for label in (tutorial.title, tutorial.body, tutorial.status):
            assert label.height() >= label.heightForWidth(label.width()), step.title
        if index == 0:
            assert not tutorial.holes
            continue
        assert tutorial.holes, step.title
        for hole in tutorial.holes:
            assert not hole.isEmpty() and bounds.contains(hole), step.title
    help_hole = tutorial.holes[0]
    menu = window.menuBar()
    assert QRect(menu.mapTo(window, QPoint()), menu.size()).intersects(help_hole)
    tutorial.finish()


def test_the_tour_expands_collapsed_panels_it_points_at(
    window: MainWindow, app: QApplication
) -> None:
    window.controller.prepare("tavern.png")
    window.set_all_sections(False)
    tutorial = window.start_tutorial()
    for index, step in enumerate(tutorial.steps):
        tutorial.go(index)
        app.processEvents()
        tutorial.poll()
        for target in step.targets():
            if isinstance(target, QWidget):
                section = window.section_of(target)
                assert section is None or section.expanded, step.title
                assert target.isVisibleTo(window), step.title
        assert tutorial.holes or index == 0, step.title
    assert all(section.expanded for section in window.sections.values())
    tutorial.finish()


def test_tour_follows_window_resize(window: MainWindow, app: QApplication) -> None:
    tutorial = window.start_tutorial()
    window.resize(window.width() + 120, window.height() + 60)
    app.processEvents()
    assert tutorial.geometry() == window.rect()
    tutorial.finish()


def test_escape_cancels_a_half_drawn_shape_before_it_ends_the_tour(
    window: MainWindow, app: QApplication
) -> None:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    tutorial = window.start_tutorial()
    session = window.session
    session.set_tool("circle")
    click(session, 5.5, 5.5)
    assert session.shapes.pending
    QTest.keyClick(window.preview, Qt.Key.Key_Escape)
    assert not session.shapes.pending and session.tool == "circle"
    assert window.tutorial is tutorial and tutorial.isVisible()
    # With nothing half-drawn Esc keeps its tour meaning, even over the preview.
    QTest.keyClick(window.preview, Qt.Key.Key_Escape)
    app.processEvents()
    assert window.tutorial is None
    assert session.tool == "circle"


SHAPE_TOOLS = ("select", "circle", "rectangle", "edit")
SHAPE_STEPS = [
    "Shapes on the map",
    "Tool: Circle",
    "Place a circle",
    "Shape look",
    "Place a square",
    "Select and move",
    "Resize a shape",
    "Delete shapes",
]


@pytest.fixture
def shared(window: MainWindow) -> Tutorial:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    return window.start_tutorial()


def drag(session: MapSession, start: tuple[float, float], end: tuple[float, float]) -> None:
    session.shapes.press(QPointF(*start), tolerance=0.1)
    session.shapes.move(QPointF(*end))
    session.shapes.release(QPointF(*end))


def test_the_shape_steps_come_after_the_fog_steps_and_before_closing(
    window: MainWindow,
) -> None:
    titles = [step.title for step in window.start_tutorial().steps]
    first = titles.index(SHAPE_STEPS[0])
    assert titles[first : first + len(SHAPE_STEPS)] == SHAPE_STEPS
    assert titles.index("DM fog opacity") < first
    assert titles[first + len(SHAPE_STEPS)] == "Close the map"
    assert titles[-1] == "Help is always here"


def test_the_intro_highlights_the_shape_tools_as_one_group(shared: Tutorial) -> None:
    window = shared.main
    shared.go(step_index(shared, "Shapes on the map"))
    assert len(shared.holes) == 1 and shared.next_button.isEnabled()
    hole = shared.holes[0]
    bar = window.tool_bar
    shape_buttons = [bar.widgetForAction(window.tool_actions[key]) for key in SHAPE_TOOLS]
    shape_buttons += [bar.widgetForAction(bar.delete_action), bar.widgetForAction(bar.clear_action)]
    for button in shape_buttons:
        assert button is not None and hole.contains(visible_rect(button, window))
    for key in ("pan", "hide", "reveal"):
        button = bar.widgetForAction(window.tool_actions[key])
        assert button is not None and not hole.contains(visible_rect(button, window).center())


def test_a_kind_registered_later_joins_the_highlighted_tool_group(
    app: QApplication, maps: Path, shape_registry: dict[str, type]
) -> None:
    register_shape(DiamondShape)
    window = MainWindow(MemoryStore(), restore=False)
    try:
        assert window.controller.set_library(maps)
        window.show()
        app.processEvents()
        tutorial = window.start_tutorial()
        tutorial.go(step_index(tutorial, "Shapes on the map"))
        button = window.tool_bar.widgetForAction(window.tool_actions["diamond"])
        assert len(tutorial.holes) == 1
        assert button is not None and tutorial.holes[0].contains(visible_rect(button, window))
    finally:
        window.close()
        app.processEvents()


def test_shape_steps_wait_for_a_prepared_and_shown_map(window: MainWindow) -> None:
    tutorial = window.start_tutorial()
    tutorial.go(step_index(tutorial, "Tool: Circle"))
    assert "Needs a prepared map" in tutorial.status.text()
    assert not tutorial.next_button.isEnabled() and tutorial.skip_button.isVisibleTo(tutorial)
    window.controller.prepare("tavern.png")
    tutorial.poll()
    assert "Needs the map on the player display" in tutorial.status.text()
    assert window.controller.show()
    tutorial.poll()
    assert tutorial.status.text() == "Waiting: select the Circle tool."


def test_steps_that_act_on_a_shape_need_one(shared: Tutorial) -> None:
    for title in ("Select and move", "Resize a shape", "Delete shapes"):
        shared.go(step_index(shared, title))
        assert "Needs a shape on the map" in shared.status.text(), title
        assert not shared.next_button.isEnabled(), title
    place(shared.main.session, "circle", (5.5, 5.5), (7.5, 5.5))
    shared.poll()
    assert shared.status.text() == "Waiting: delete a shape."


def test_the_tool_and_placing_steps_follow_what_the_user_does(shared: Tutorial) -> None:
    window, session = shared.main, shared.main.session
    shared.go(step_index(shared, "Tool: Circle"))
    assert not shared.completed and len(shared.holes) == 1
    window.tool_actions["circle"].trigger()
    shared.poll()
    assert shared.completed

    shared.go(step_index(shared, "Place a circle"))
    assert not shared.completed
    place(session, "rectangle", (1, 1), (3, 2))
    shared.poll()
    assert not shared.completed, "only a circle counts here"
    place(session, "circle", (5.5, 5.5), (7.5, 5.5))
    shared.poll()
    assert shared.completed

    shared.go(step_index(shared, "Place a square"))
    assert not shared.completed, "the rectangle from before the step does not count"
    place(session, "rectangle", (1, 4), (3, 5))
    shared.poll()
    assert shared.completed


def test_the_look_step_shows_the_whole_panel_and_waits_for_a_change(shared: Tutorial) -> None:
    window = shared.main
    shared.go(step_index(shared, "Shape look"))
    panel = window.shape_panel
    full = QRect(panel.mapTo(window, QPoint()), panel.size())
    visible = visible_rect(panel, window)
    # Only the height matters: font metrics can make the column scroll sideways.
    assert (visible.top(), visible.bottom()) == (full.top(), full.bottom()), "scrolled into view"
    assert not shared.completed
    panel.border_spin.setValue(panel.border_spin.value() + 3)
    shared.poll()
    assert shared.completed


def test_moving_and_resizing_are_told_apart(shared: Tutorial) -> None:
    window, session = shared.main, shared.main.session
    place(session, "circle", (5.5, 5.5), (7.5, 5.5))
    session.set_tool("select")
    move, resize = step_index(shared, "Select and move"), step_index(shared, "Resize a shape")

    shared.go(move)
    window.shape_panel.border_spin.setValue(9)
    shared.poll()
    assert not shared.completed, "restyling is not moving"
    place(session, "edit", (5.5, 5.5), (8.5, 5.5))
    shared.poll()
    assert not shared.completed, "resizing is not moving"
    shared.go(move)
    drag(session, (5.5, 5.5), (6.5, 5.5))
    shared.poll()
    assert shared.completed

    shared.go(resize)
    drag(session, (6.5, 5.5), (5.5, 5.5))
    shared.poll()
    assert not shared.completed, "moving is not resizing"
    place(session, "edit", (6.5, 5.5), (8.5, 5.5))
    shared.poll()
    assert shared.completed


def test_the_delete_step_accepts_delete_and_remove_all(shared: Tutorial) -> None:
    window, session = shared.main, shared.main.session
    place(session, "circle", (5.5, 5.5), (7.5, 5.5))
    place(session, "rectangle", (1, 1), (3, 2))
    shared.go(step_index(shared, "Delete shapes"))
    assert len(shared.holes) == 3 and not shared.completed
    window.tool_bar.delete_action.trigger()
    shared.poll()
    assert shared.completed
    shared.go(step_index(shared, "Delete shapes"))
    assert not shared.completed
    window.tool_bar.clear_action.trigger()
    shared.poll()
    assert shared.completed and session.shapes.count == 0
