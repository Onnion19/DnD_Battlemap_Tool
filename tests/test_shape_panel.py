"""Style controls for the shapes: sliders, colour pickers and what they apply to."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QColorDialog, QWidget
from shape_support import Emissions, place

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import Size
from battlemap_manager.overlays import Audience, Space
from battlemap_manager.shapes import MAX_BORDER_PX, CircleShape, ShapeStyle
from battlemap_manager.ui.color_dialog import ColorPicker
from battlemap_manager.ui.shape_panel import ShapePanel, swatch
from battlemap_manager.view import context_for

CIRCLE = ((5.5, 5.5), (7.5, 5.5))
DEFAULT = ShapeStyle()


@pytest.fixture
def shown(window: MainWindow) -> MainWindow:
    window.controller.prepare("tavern.png")
    assert window.controller.show()
    return window


def run_picker(
    app: QApplication,
    picker: ColorPicker,
    open_dialog: Callable[[], None],
    act: Callable[[QColorDialog], None],
) -> None:
    """Opens a modal picker and drives it from the event loop; ``act`` must close it."""
    failures: list[BaseException] = []
    attempts = 0

    def drive() -> None:
        nonlocal attempts
        dialog = picker.dialog
        if dialog is None or not dialog.isVisible():
            attempts += 1
            if attempts < 300:
                QTimer.singleShot(10, drive)
            return
        try:
            act(dialog)
        except BaseException as exc:  # surfaced after the modal loop ends
            failures.append(exc)
            dialog.reject()

    QTimer.singleShot(0, drive)
    open_dialog()
    app.processEvents()
    if failures:
        raise failures[0]


def selected_style(window: MainWindow) -> ShapeStyle:
    shape = window.session.shapes.selected
    assert shape is not None
    return shape.style


def recolored(style: ShapeStyle, field: str, color: str) -> ShapeStyle:
    if field == "border_color":
        return replace(style, border_color=color)
    assert field == "fill_color"
    return replace(style, fill_color=color)


def test_the_panel_follows_the_fog_panel(window: MainWindow) -> None:
    controls = window.controls_scroll.widget()
    assert controls is not None
    layout = controls.layout()
    assert layout is not None
    items = [layout.itemAt(index) for index in range(layout.count())]
    widgets = [item.widget() for item in items if item is not None]
    assert [w for w in widgets if w is not None] == list(window.sections.values())
    assert [section.panel for section in window.sections.values()] == [
        window.library_panel,
        window.display_panel,
        window.grid_panel,
        window.fog_panel,
        window.shape_panel,
    ]
    assert isinstance(window.shape_panel, ShapePanel)
    assert window.sections["shapes"].header.text() == "Shapes"


def test_the_sliders_cover_the_style_limits(window: MainWindow) -> None:
    panel = window.shape_panel
    for field, top in ((panel.border_field, MAX_BORDER_PX), (panel.fill_field, 100)):
        assert field.slider.minimum() == field.spin.minimum() == 0
        assert field.slider.maximum() == field.spin.maximum() == top
    assert panel.border_spin.suffix() == " px" and panel.fill_spin.suffix() == " %"
    assert panel.border_spin.value() == DEFAULT.border_px
    assert panel.fill_spin.value() == DEFAULT.fill_opacity
    assert panel.border_spin.toolTip() and panel.fill_spin.toolTip()
    assert panel.border_field.slider.toolTip() == panel.border_spin.toolTip()


def test_it_is_enabled_only_while_shapes_can_be_drawn(window: MainWindow) -> None:
    panel = window.shape_panel
    assert not panel.isEnabled() and "Show the map" in panel.status_label.text()
    window.controller.prepare("tavern.png")
    assert not panel.isEnabled()
    assert window.controller.show()
    assert panel.isEnabled() and "No shape selected" in panel.status_label.text()
    window.controller.suspend()
    assert not panel.isEnabled()
    assert window.controller.show()
    assert panel.isEnabled()
    window.controller.prepare("tavern.png")
    assert window.controller.show_ruler()
    assert not panel.isEnabled()


def test_without_a_selection_the_controls_set_the_look_of_the_next_shape(
    shown: MainWindow,
) -> None:
    panel, session = shown.shape_panel, shown.session
    panel.border_spin.setValue(9)
    panel.fill_field.slider.setValue(80)
    assert session.shapes.style == replace(DEFAULT, border_px=9.0, fill_opacity=80)
    assert session.shapes.count == 0
    place(session, "circle", *CIRCLE)
    assert selected_style(shown) == replace(DEFAULT, border_px=9.0, fill_opacity=80)


def test_with_a_selection_the_controls_restyle_that_shape(shown: MainWindow) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    place(session, "rectangle", (1, 1), (3, 2))
    session.shapes.select("shape-1")
    before = session.shapes.shapes
    panel.border_spin.setValue(12)
    panel.fill_field.slider.setValue(60)
    after = session.shapes.shapes
    assert after[0].style == replace(DEFAULT, border_px=12.0, fill_opacity=60)
    assert after[0] == before[0].with_style(after[0].style)
    assert after[1] == before[1]
    assert isinstance(after[0], CircleShape)
    assert [entry.identity for entry in session.shapes.entries] == ["shape-1", "shape-2"]
    # The next shape starts with the look just chosen.
    place(session, "rectangle", (1, 4), (2, 5))
    assert selected_style(shown) == replace(DEFAULT, border_px=12.0, fill_opacity=60)


def test_slider_and_number_box_stay_linked(shown: MainWindow) -> None:
    panel = shown.shape_panel
    panel.border_field.slider.setValue(14)
    assert panel.border_spin.value() == 14
    assert shown.session.shapes.style.border_px == 14.0
    panel.fill_spin.setValue(25)
    assert panel.fill_field.slider.value() == 25
    assert shown.session.shapes.style.fill_opacity == 25
    panel.border_spin.setValue(0)
    assert panel.border_field.slider.value() == 0
    assert shown.session.shapes.style.border_px == 0.0


def test_selecting_another_shape_shows_its_look(shown: MainWindow) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    panel.border_spin.setValue(2)
    panel.fill_spin.setValue(10)
    place(session, "rectangle", (1, 1), (3, 2))
    panel.border_spin.setValue(15)
    panel.fill_spin.setValue(90)
    assert "Rectangle" in panel.status_label.text() or "Square" in panel.status_label.text()
    session.shapes.select("shape-1")
    assert (panel.border_spin.value(), panel.fill_spin.value()) == (2, 10)
    assert (panel.border_field.slider.value(), panel.fill_field.slider.value()) == (2, 10)
    assert panel.status_label.text().startswith("Selected: Circle")
    session.shapes.select("shape-2")
    assert (panel.border_spin.value(), panel.fill_spin.value()) == (15, 90)
    session.shapes.select(None)
    assert "No shape selected" in panel.status_label.text()


def test_one_change_is_one_update(shown: MainWindow) -> None:
    session = shown.session
    place(session, "circle", *CIRCLE)
    shape_updates, scene_updates = Emissions(session.shapes.changed), Emissions(session.changed)
    shown.shape_panel.border_spin.setValue(11)
    assert shape_updates.count == 1 and scene_updates.count == 1
    shown.shape_panel.border_spin.setValue(11)
    assert scene_updates.count == 1


@pytest.mark.parametrize(
    ("opener", "field", "start"),
    [
        ("choose_border_color", "border_color", DEFAULT.border_color),
        ("choose_fill_color", "fill_color", DEFAULT.fill_color),
    ],
)
def test_color_pickers_preview_live_and_cancel_restores(
    shown: MainWindow, app: QApplication, opener: str, field: str, start: str
) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    original = selected_style(shown)

    def act(dialog: QColorDialog) -> None:
        assert not dialog.testOption(QColorDialog.ColorDialogOption.ShowAlphaChannel)
        assert dialog.currentColor().name() == start
        dialog.setCurrentColor(QColor("#00ff00"))
        assert selected_style(shown) == recolored(original, field, "#00ff00")
        dialog.setCurrentColor(QColor("#0000ff"))
        assert selected_style(shown) == recolored(original, field, "#0000ff")
        dialog.reject()

    run_picker(app, panel.picker, getattr(panel, opener), act)
    assert selected_style(shown) == original
    assert session.shapes.style == original
    assert panel.picker.dialog is None


@pytest.mark.parametrize(
    ("opener", "field"),
    [("choose_border_color", "border_color"), ("choose_fill_color", "fill_color")],
)
def test_color_pickers_keep_the_choice_on_ok(
    shown: MainWindow, app: QApplication, opener: str, field: str
) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    original = selected_style(shown)

    def act(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#123456"))
        dialog.accept()

    run_picker(app, panel.picker, getattr(panel, opener), act)
    assert selected_style(shown) == recolored(original, field, "#123456")
    assert session.shapes.style == selected_style(shown)
    assert panel.picker.dialog is None


def test_color_pickers_set_the_default_when_nothing_is_selected(
    shown: MainWindow, app: QApplication
) -> None:
    panel, session = shown.shape_panel, shown.session

    def keep(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#ffaa00"))
        assert session.shapes.style.fill_color == "#ffaa00"
        dialog.accept()

    run_picker(app, panel.picker, panel.choose_fill_color, keep)
    assert session.shapes.style == replace(DEFAULT, fill_color="#ffaa00")

    def drop(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#101010"))
        assert session.shapes.style.border_color == "#101010"
        dialog.reject()

    run_picker(app, panel.picker, panel.choose_border_color, drop)
    assert session.shapes.style == replace(DEFAULT, fill_color="#ffaa00")
    place(session, "circle", *CIRCLE)
    assert selected_style(shown) == replace(DEFAULT, fill_color="#ffaa00")


def test_the_buttons_show_the_current_colors(shown: MainWindow, app: QApplication) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    session.shapes.set_style(replace(DEFAULT, border_color="#112233", fill_color="#445566"))
    for button, color in ((panel.border_button, "#112233"), (panel.fill_button, "#445566")):
        assert not button.icon().isNull() and color in button.toolTip()
        image = button.icon().pixmap(button.iconSize()).toImage()
        assert image.pixelColor(image.width() // 2, image.height() // 2).name() == color
    assert swatch("#ffffff").pixmap(26, 14).toImage() != swatch("#000000").pixmap(26, 14).toImage()


def test_pan_and_zoom_do_not_rebuild_unchanged_swatches(shown: MainWindow) -> None:
    panel, session = shown.shape_panel, shown.session
    keys = (panel.border_button.icon().cacheKey(), panel.fill_button.icon().cacheKey())
    session.pan(10, 5)
    session.zoom(1)
    assert (panel.border_button.icon().cacheKey(), panel.fill_button.icon().cacheKey()) == keys


def test_style_changes_reach_the_player_display(shown: MainWindow, app: QApplication) -> None:
    panel, session = shown.shape_panel, shown.session
    place(session, "circle", *CIRCLE)
    panel.fill_spin.setValue(100)

    def act(dialog: QColorDialog) -> None:
        dialog.setCurrentColor(QColor("#0000ff"))
        dialog.accept()

    run_picker(app, panel.picker, panel.choose_fill_color, act)
    player = shown.controller.window
    assert player is not None
    app.processEvents()
    canvas = player.canvas
    size = Size(canvas.width(), canvas.height())
    center = (
        context_for(session, size, Audience.PLAYERS).transform(Space.GRID).map(QPointF(5.5, 5.5))
    )
    assert 0 <= center.x() < size.width and 0 <= center.y() < size.height
    image = canvas.grab().toImage()
    ratio = image.devicePixelRatio()
    pixel = image.pixelColor(round(center.x() * ratio), round(center.y() * ratio))
    assert pixel.name() == "#0000ff"


def fully_visible(window: MainWindow, widget: QWidget) -> bool:
    viewport = window.controls_scroll.viewport()
    top = widget.mapTo(viewport, QPoint()).y()
    return top >= 0 and top + widget.height() <= viewport.height()


def scroll_to_top(window: MainWindow) -> None:
    window.controls_scroll.verticalScrollBar().setValue(0)
    # Guards the tests below: they prove nothing if the panel always fits.
    assert not fully_visible(window, window.shape_panel)


def test_choosing_a_shape_tool_brings_the_panel_into_view(shown: MainWindow) -> None:
    scroll_to_top(shown)
    shown.session.set_tool("circle")
    assert fully_visible(shown, shown.shape_panel)
    scroll_to_top(shown)
    shown.session.set_tool("select")
    assert fully_visible(shown, shown.shape_panel)


def test_the_fog_tools_leave_the_column_alone(shown: MainWindow) -> None:
    shown.fog_panel.fog_check.setChecked(True)
    scroll_to_top(shown)
    shown.session.set_tool("hide")
    shown.session.set_tool("reveal")
    shown.session.set_tool("pan")
    assert shown.controls_scroll.verticalScrollBar().value() == 0


def test_selecting_a_shape_brings_the_panel_into_view(shown: MainWindow) -> None:
    session = shown.session
    place(session, "circle", *CIRCLE)
    session.shapes.select(None)
    scroll_to_top(shown)
    session.shapes.select("shape-1")
    assert fully_visible(shown, shown.shape_panel)


def test_unrelated_updates_do_not_drag_the_column_back(shown: MainWindow) -> None:
    session = shown.session
    place(session, "circle", *CIRCLE)
    assert fully_visible(shown, shown.shape_panel)
    scroll_to_top(shown)
    shown.grid_panel.buttons["Cells +"].click()
    session.shapes.set_style(replace(DEFAULT, border_px=7.0))
    session.shapes.select("shape-1")
    assert shown.controls_scroll.verticalScrollBar().value() == 0


def test_reveal_only_scrolls_to_widgets_in_the_controls_column(shown: MainWindow) -> None:
    scroll_to_top(shown)
    assert not shown.reveal(shown.preview)
    assert shown.controls_scroll.verticalScrollBar().value() == 0
    assert shown.reveal(shown.shape_panel)
    assert fully_visible(shown, shown.shape_panel)
