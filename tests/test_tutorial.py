from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator, QWidget

from battlemap_manager.main_window import TUTORIAL_DONE, MainWindow
from battlemap_manager.settings import MemoryStore
from battlemap_manager.ui.library_panel import ROLE
from battlemap_manager.ui.tutorial import Tutorial, visible_rect


def center(widget: QWidget, window: MainWindow) -> QPoint:
    return visible_rect(widget, window).center()


def step_index(tutorial: Tutorial, title: str) -> int:
    return next(i for i, step in enumerate(tutorial.steps) if step.title == title)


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


def test_tour_follows_window_resize(window: MainWindow, app: QApplication) -> None:
    tutorial = window.start_tutorial()
    window.resize(window.width() + 120, window.height() + 60)
    app.processEvents()
    assert tutorial.geometry() == window.rect()
    tutorial.finish()
