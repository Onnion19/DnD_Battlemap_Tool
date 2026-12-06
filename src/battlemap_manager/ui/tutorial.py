"""Guided, replayable tour that spotlights each control and waits for the user's action."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QRegion,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..tools import FOG_TOOLS, PAN

if TYPE_CHECKING:
    from ..main_window import MainWindow

Target = QWidget | QRect
DIM = QColor(0, 0, 0, 185)
ACCENT = QColor("#3daee9")
PADDING = 4
GAP = 16


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    targets: Callable[[], Sequence[Target]] = lambda: ()
    task: str = ""
    """Describes the awaited action; ``done`` decides when it happened."""
    done: Callable[[object], bool] | None = None
    """Receives the value of ``snapshot`` taken when the step was entered."""
    snapshot: Callable[[], object] = lambda: None
    blocked: bool = False
    """Highlight only; clicking is disabled (e.g. actions that would end the tour's map)."""
    needs_map: bool = False
    needs_shared: bool = False
    """The step only works while the map is shown on the player display (shapes)."""
    needs_shape: bool = False
    """The step acts on a shape, so at least one must exist."""


def visible_rect(widget: QWidget, top: QWidget) -> QRect:
    """Widget rectangle in ``top`` coordinates, clipped by its parents (scroll areas)."""
    if not widget.isVisibleTo(top):
        return QRect()
    rect = QRect(widget.mapTo(top, QPoint()), widget.size())
    parent = widget.parentWidget()
    while parent is not None and parent is not top:
        rect &= QRect(parent.mapTo(top, QPoint()), parent.size())
        parent = parent.parentWidget()
    return rect


def build_steps(window: MainWindow) -> list[Step]:
    session, controller = window.session, window.controller
    library, display = window.library_panel, window.display_panel
    grid, fog, presentation = window.grid_panel, window.fog_panel, window.presentation_panel
    tools = presentation.tool_bar

    def button_of(action: QAction | None) -> list[Target]:
        button = None if action is None else tools.widgetForAction(action)
        return [] if button is None else [button]

    def tool_button(key: str) -> list[Target]:
        return button_of(tools.actions_by_tool.get(key))

    def shape_tools() -> list[Target]:
        """One highlight around the neighboring shape tools and commands."""
        actions = [
            action
            for key, action in tools.actions_by_tool.items()
            if key != PAN and key not in FOG_TOOLS
        ]
        box = QRect()
        for action in (*actions, tools.delete_action, tools.clear_action):
            button = tools.widgetForAction(action)
            if button is not None:
                box |= visible_rect(button, window)
        return [] if box.isEmpty() else [box]

    def count_of(kind: str) -> int:
        return sum(1 for shape in session.shapes.shapes if shape.kind == kind)

    def placed(kind: str) -> Callable[[object], bool]:
        def check(before: object) -> bool:
            return isinstance(before, int) and count_of(kind) > before

        return check

    def outlines() -> dict[str, QRectF]:
        entries, found = session.shapes.entries, session.shapes.shapes
        return {
            entry.identity: shape.outline_bounds()
            for entry, shape in zip(entries, found, strict=True)
        }

    def then_and_now(before: object) -> list[tuple[QRectF, QRectF]]:
        """The outline of each shape that was there when the step began, then and now."""
        if not isinstance(before, dict):
            return []
        now = outlines()
        return [(old, now[identity]) for identity, old in before.items() if identity in now]

    def moved(before: object) -> bool:
        return any(
            old.size() == new.size() and old.topLeft() != new.topLeft()
            for old, new in then_and_now(before)
        )

    def resized(before: object) -> bool:
        return any(old.size() != new.size() for old, new in then_and_now(before))

    def center() -> object:
        view = session.view
        return None if view is None else (view.center_x, view.center_y)

    def zoom() -> object:
        return None if session.view is None else session.view.zoom

    def strokes(tool: str) -> Callable[[object], bool]:
        def check(before: object) -> bool:
            return session.tool == tool and isinstance(before, int) and session.fog_strokes > before

        return check

    def help_menu() -> list[Target]:
        return menu_title(window.help_menu)

    def menu_title(menu: QMenu) -> list[Target]:
        bar = window.menuBar()
        rect = bar.actionGeometry(menu.menuAction())
        return [QRect(bar.mapTo(window, rect.topLeft()), rect.size())]

    return [
        Step(
            "Welcome to Battlemap Manager",
            "This tour walks through every feature using your own maps. The highlighted "
            "control stays clickable while the rest of the window is dimmed.\n\n"
            "Do what each step asks; Next unlocks once it is done. Skip step moves on "
            "without doing it, and Exit tour (or Esc) stops at any time. Replay it later "
            "from Help \N{RIGHTWARDS ARROW} Replay tutorial.",
        ),
        Step(
            "Choose your maps folder",
            "Click Choose folder and pick the folder with your PNG, WebP or JPEG battlemaps; "
            "subfolders are included and the folder is remembered next time. Refresh "
            "rescans it after adding files; Open folder shows it in Explorer.",
            lambda: [library.choose_button, library.refresh_button, library.open_button],
            "choose a maps folder",
            lambda _: controller.library is not None,
        ),
        Step(
            "Find a map",
            "Type part of a name in the filter to narrow the list, then click a map to select it.",
            lambda: [library.filter_edit, library.tree],
            "select a map in the list",
            lambda _: library.selected_map() is not None,
        ),
        Step(
            "Prepare it privately",
            "Prepare privately loads the map in your DM preview only; players see nothing "
            "yet. Double-clicking a map does the same. Preparing a different map later "
            "blacks out the player display until you press Show again.",
            lambda: [library.prepare_button],
            "prepare a map",
            lambda _: session.path is not None and not controller.ruler,
        ),
        Step(
            "Your private preview",
            "This is the DM preview. The yellow rectangle marks the area currently visible "
            "on the player display. Nothing you do here reaches the players until the map "
            "is shown.",
            lambda: [presentation.preview],
            needs_map=True,
        ),
        Step(
            "Pick the player screen",
            "Screen selects where players look: Automatic uses another monitor, In a window "
            "is handy for testing on one screen. Picture width is the visible width of that "
            "screen in cm (not the diagonal); it keeps every grid cell 1 inch (2.54 cm) wide "
            "on the real screen.",
            lambda: [display.screen_combo, display.width_spin],
        ),
        Step(
            "Calibration ruler",
            "Show ruler on player display draws a ruler of 10 cells that must measure "
            "25.4 cm. If it does not, correct Picture width. It replaces the current map, so "
            "try it after the tour.",
            lambda: [display.ruler_button],
            blocked=True,
        ),
        Step(
            "Show it to the players",
            "Press Show on player display. The map opens fullscreen on the selected screen, "
            "or as a window if there is no second screen (move it aside and come back "
            "here). Status changes from PRIVATE to SHARED.",
            lambda: [presentation.show_button],
            "show the map on the player display",
            lambda _: session.shared,
            needs_map=True,
        ),
        Step(
            "Zoom",
            "Zoom - and Zoom + scale only the image; grid cells keep their physical size. "
            "Fit shows the whole map again. Zoom in now so there is room to pan.",
            lambda: [grid.buttons["Zoom -"], grid.buttons["Zoom +"], grid.buttons["Fit"]],
            "change the zoom",
            lambda before: session.view is not None and session.view.zoom != before,
            zoom,
            needs_map=True,
        ),
        Step(
            "Rotate the map",
            "The curved arrows rotate the map, fog, grid and shapes together by 90 degrees "
            "clockwise or counterclockwise, before or during casting. Zoom and physical cell "
            "size stay the same; Fit fits the rotated map. Preparing a map resets rotation.",
            lambda: [
                *button_of(tools.rotate_ccw_action),
                *button_of(tools.rotate_cw_action),
            ],
            "rotate the map in either direction",
            lambda before: session.view is not None and session.view.quarter_turns != before,
            lambda: None if session.view is None else session.view.quarter_turns,
            needs_map=True,
        ),
        Step(
            "DM preview orientation",
            "Keep DM preview upright is checked by default: your map stays upright while "
            "the yellow outline tracks the rotated player view. Uncheck it to rotate the "
            "preview with the players. Your choice is remembered; switching it never "
            "changes the player view.",
            lambda: [presentation.upright_check],
            needs_map=True,
        ),
        Step(
            "Pan",
            "With the Pan tool selected, click or drag on the preview to move what the "
            "players see. The yellow rectangle follows.",
            lambda: [*tool_button("pan"), presentation.preview],
            "click or drag on the preview to pan",
            lambda before: before is not None and center() != before,
            center,
            needs_map=True,
        ),
        Step(
            "Grid",
            "Show square grid toggles the grid (Ctrl+G). Cells - and Cells + change the cell "
            "size; 1 inch restores the physical 2.54 cm cell. Grid color, Grid opacity and "
            "Grid line width change how it looks.",
            lambda: [
                grid.buttons["Cells -"],
                grid.buttons["Cells +"],
                grid.buttons["1 inch"],
                grid.grid_check,
                grid.color_button,
                grid.opacity_field,
                grid.width_field,
            ],
            needs_map=True,
        ),
        Step(
            "Grid offset",
            "If the grid lines do not match squares painted on the map, slide Grid offset X "
            "and Y (0 up to one cell) until they line up. Offsets are saved per map. "
            "X and Y follow the original map axes and rotate with the map.",
            lambda: [grid.offset_fields["x"], grid.offset_fields["y"]],
            needs_map=True,
        ),
        Step(
            "Fog of war",
            "Tick Enable fog. The players' view becomes fully black and you reveal only what "
            "they should see. Fog is temporary: closing or replacing the map discards it.",
            lambda: [fog.fog_check],
            "enable fog",
            lambda _: session.fog_enabled,
            needs_map=True,
        ),
        Step(
            "Brush: remove fog",
            "These tool icons choose what the left mouse button does on the preview. Select "
            "Brush remove fog (hover an icon to see its name).",
            lambda: tool_button("reveal"),
            "select Brush remove fog",
            lambda _: session.tool == "reveal",
            needs_map=True,
        ),
        Step(
            "Reveal an area",
            "Left-drag on the preview to clear fog; the player display updates as you paint. "
            "In the preview fog is see-through so you still see the map below.",
            lambda: [presentation.preview],
            "paint on the preview with Remove fog",
            strokes("reveal"),
            lambda: session.fog_strokes,
            needs_map=True,
        ),
        Step(
            "Brush size and softness",
            "Outer radius: the brush has no effect beyond it. Inner radius: a hard core. "
            "Between them is a soft band whose width is shown as Feather width; equal radii "
            "give a hard brush. Drag a slider or type a value (1-250 image px). Try a few "
            "settings and paint again.",
            lambda: [fog.brush_fields["outer"], fog.brush_fields["inner"], fog.feather_label],
            needs_map=True,
        ),
        Step(
            "Opacity targets",
            "Inner target opacity is applied inside the hard core. In the soft band the "
            "fog eases (smoothstep) from no change at the outer radius to the Outer band "
            "target at the inner radius. 0% is clear, 50% dim light, 100% black. For "
            "example Remove fog with inner 0% and outer 50% clears a room with a dim edge. "
            "Each brush remembers its own targets.",
            lambda: [fog.brush_fields["inner_target"], fog.brush_fields["outer_target"]],
            needs_map=True,
        ),
        Step(
            "Brush: add fog",
            "Select Brush add fog and paint on the preview to cover areas again. Add fog only "
            "increases fog toward its targets and Remove fog only reduces it, so repeated "
            "passes never overshoot.",
            lambda: [*tool_button("hide"), presentation.preview],
            "select Brush add fog and paint",
            strokes("hide"),
            lambda: session.fog_strokes,
            needs_map=True,
        ),
        Step(
            "Right-drag always pans",
            "Keep a brush selected and right-drag on the preview: the right button always "
            "pans, so you can paint and move the map without switching tools. (Zoom in first "
            "if the whole map fits.)",
            lambda: [presentation.preview],
            "right-drag on the preview with a brush selected",
            lambda before: before is not None and session.tool in FOG_TOOLS and center() != before,
            center,
            needs_map=True,
        ),
        Step(
            "DM fog opacity",
            "Sets how see-through fog looks in your preview only. Players always get the real fog.",
            lambda: [fog.dm_opacity_field],
            needs_map=True,
        ),
        Step(
            "Shapes on the map",
            "The toolbar also has shape tools: Select, Circle, Square, Edit size, Delete "
            "and Remove all. Use them to mark areas of effect, hazards or objects while "
            "you play. Shapes snap to the grid and appear on your preview and on the player "
            "display. They stay until you delete them, close the map or replace it. The "
            "tools unlock once the map is shown on the player display.",
            shape_tools,
        ),
        Step(
            "Tool: Circle",
            "Select the Circle tool (hover an icon to see its name and a hint). While a "
            "shape tool is active the left mouse button draws or selects shapes on the "
            "preview; the right button still pans.",
            lambda: tool_button("circle"),
            "select the Circle tool",
            lambda _: session.tool == "circle",
            needs_map=True,
            needs_shared=True,
        ),
        Step(
            "Place a circle",
            "Click a cell to set the center, then move out: the circle grows in half-cell "
            "steps, so its diameter is always a whole number of cells (one at least), and a "
            "live preview follows the pointer on your screen only. Click again to place it; "
            "dragging from the center and releasing works too. Esc cancels a half-drawn "
            "shape.",
            lambda: [presentation.preview],
            "place a circle on the preview",
            placed("circle"),
            lambda: count_of("circle"),
            needs_map=True,
            needs_shared=True,
        ),
        Step(
            "Shape look",
            "The new shape is selected (cyan outline). Border width, Border color, "
            "Interior color and Interior opacity restyle it live on both screens. With no "
            "shape selected the same controls set the look of the next shapes you draw. "
            "Change one of them now.",
            lambda: [window.shape_panel],
            "change a shape setting",
            lambda before: session.shapes.style != before,
            lambda: session.shapes.style,
            needs_map=True,
            needs_shared=True,
        ),
        Step(
            "Place a square",
            "Select the Square tool, click one corner and then the opposite corner; both "
            "snap to grid lines. Hold Shift for an exact square, or release it for any "
            "rectangle.",
            lambda: [*tool_button("rectangle"), presentation.preview],
            "place a square on the preview",
            placed("rectangle"),
            lambda: count_of("rectangle"),
            needs_map=True,
            needs_shared=True,
        ),
        Step(
            "Select and move",
            "Placing a shape returns to the Select tool (or pick it here). Click a shape to "
            "select it, drag it to move it in whole cells, and click empty space to "
            "deselect. Esc while dragging puts it back. Move a shape now.",
            lambda: [*tool_button("select"), presentation.preview],
            "drag a shape on the preview",
            moved,
            outlines,
            needs_map=True,
            needs_shared=True,
            needs_shape=True,
        ),
        Step(
            "Resize a shape",
            "With a shape selected choose Edit size, click a new center (circle) or corner "
            "(square), then click again to set the new size. It keeps its colors and "
            "border. Pick a different size to continue.",
            lambda: [*tool_button("edit"), presentation.preview],
            "redraw the selected shape at another size",
            resized,
            outlines,
            needs_map=True,
            needs_shared=True,
            needs_shape=True,
        ),
        Step(
            "Delete shapes",
            "Select a shape and press Del or the bin button to delete it. Remove all "
            "shapes clears the whole map at once, without asking. Closing the map or "
            "preparing another one also removes every shape.",
            lambda: [
                *button_of(tools.delete_action),
                *button_of(tools.clear_action),
                presentation.preview,
            ],
            "delete a shape",
            lambda before: isinstance(before, int) and session.shapes.count < before,
            lambda: session.shapes.count,
            needs_map=True,
            needs_shared=True,
            needs_shape=True,
        ),
        Step(
            "Close the map",
            "When the scene ends, Close map discards the fog and every shape and blacks out "
            "the player display. It is disabled during the tour.",
            lambda: [presentation.close_button],
            blocked=True,
        ),
        Step(
            "Export for offline play",
            "Battlemap \N{RIGHTWARDS ARROW} Export map as PNG saves the whole map at its "
            "original resolution in the current rotation, with the grid and shapes as "
            "players see them and, if you like, the fog. Show the PNG later in any image "
            "viewer, without this app. Try it after the tour.",
            lambda: menu_title(window.battlemap_menu),
            needs_map=True,
        ),
        Step(
            "Help is always here",
            "Help \N{RIGHTWARDS ARROW} Usage and calibration has a quick reference, and "
            "Replay tutorial runs this tour again. Press Finish to start playing.",
            help_menu,
        ),
    ]


class Tutorial(QWidget):
    """Dims the main window except the step's targets and shows an explaining callout."""

    finished = Signal()

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.main = window
        self.steps = build_steps(window)
        self.index = 0
        self.completed = False
        self.baseline: object = None
        self.holes: list[QRect] = []
        self.callout = QFrame(self)
        self.callout.setObjectName("tutorialCallout")
        self.callout.setFrameShape(QFrame.Shape.StyledPanel)
        self.callout.setAutoFillBackground(True)
        self.callout.setFixedWidth(380)
        background = window.palette().color(QPalette.ColorRole.Window)
        self.callout.setStyleSheet(
            f"#tutorialCallout {{ background: {background.name()}; "
            f"border: 2px solid {ACCENT.name()}; border-radius: 6px; }}"
        )
        self.progress = QLabel()
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.25)
        self.title.setFont(font)
        self.title.setWordWrap(True)
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.back_button = QPushButton("Back")
        self.skip_button = QPushButton("Skip step")
        self.next_button = QPushButton("Next")
        self.exit_button = QPushButton("Exit tour")
        self.next_button.setDefault(True)
        self.back_button.clicked.connect(lambda: self.go(self.index - 1))
        self.skip_button.clicked.connect(lambda: self.go(self.index + 1))
        self.next_button.clicked.connect(self.advance)
        self.exit_button.clicked.connect(self.finish)
        buttons = QHBoxLayout()
        buttons.addWidget(self.exit_button)
        buttons.addStretch()
        for button in (self.back_button, self.skip_button, self.next_button):
            buttons.addWidget(button)
        layout = QVBoxLayout(self.callout)
        for widget in (self.progress, self.title, self.body, self.status):
            layout.addWidget(widget)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.poll)
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(self.finish)
        window.installEventFilter(self)
        self.hide()

    @property
    def step(self) -> Step:
        return self.steps[self.index]

    def start(self) -> None:
        self.setGeometry(self.main.rect())
        self.show()
        self.go(0)
        self.timer.start()

    def finish(self) -> None:
        if not self.isVisible():
            return
        self.timer.stop()
        self.hide()
        self.main.removeEventFilter(self)
        self.finished.emit()
        self.deleteLater()

    def advance(self) -> None:
        if self.index == len(self.steps) - 1:
            self.finish()
        else:
            self.go(self.index + 1)

    def go(self, index: int) -> None:
        self.index = max(0, min(index, len(self.steps) - 1))
        step = self.step
        self.completed = False
        self.baseline = step.snapshot()
        widgets = [target for target in step.targets() if isinstance(target, QWidget)]
        for widget in widgets:
            self.main.expand_to(widget)
        for widget in widgets:
            if self.main.reveal(widget):
                break
        self.progress.setText(f"Step {self.index + 1} of {len(self.steps)}")
        self.title.setText(step.title)
        self.body.setText(step.text)
        self.back_button.setEnabled(self.index > 0)
        last = self.index == len(self.steps) - 1
        self.next_button.setText("Finish" if last else "Next")
        self.holes = []
        self.raise_()
        self.poll()

    def poll(self) -> None:
        step = self.step
        session = self.main.session
        if step.done is not None and not self.completed:
            self.completed = step.done(self.baseline)
        waiting = step.done is not None and not self.completed
        self.next_button.setEnabled(not waiting)
        self.skip_button.setVisible(waiting)
        if step.blocked:
            text = "Look only: this control is not clickable during the tour."
        elif step.done is None:
            action = "Finish" if self.index == len(self.steps) - 1 else "Next"
            text = f"Read, try the highlighted controls if you like, then press {action}."
        elif self.completed:
            text = "\N{CHECK MARK} Done. Press Next."
        elif step.needs_map and session.view is None:
            text = "Needs a prepared map: go Back to prepare one, or Skip step."
        elif step.needs_shared and not session.shared:
            text = "Needs the map on the player display: go Back to show it, or Skip step."
        elif step.needs_shape and session.shapes.count == 0:
            text = "Needs a shape on the map: go Back to place one, or Skip step."
        else:
            text = f"Waiting: {step.task}."
        self.status.setText(text)
        holes = self._resolve(step)
        height = self.callout.heightForWidth(self.callout.width())
        if holes != self.holes or height != self.callout.height():
            self.holes = holes
            self._layout()

    def _resolve(self, step: Step) -> list[QRect]:
        holes: list[QRect] = []
        for target in step.targets():
            rect = visible_rect(target, self.main) if isinstance(target, QWidget) else target
            rect = rect.adjusted(-PADDING, -PADDING, PADDING, PADDING) & self.rect()
            if not rect.isEmpty():
                holes.append(rect)
        return holes

    def _layout(self) -> None:
        width = self.callout.width()
        self.callout.resize(width, self.callout.heightForWidth(width))
        self.callout.move(self._callout_position())
        region = QRegion(self.rect())
        if not self.step.blocked:
            for hole in self.holes:
                region -= QRegion(hole)
        self.setMask(region | QRegion(self.callout.geometry()))
        self.update()

    def _callout_position(self) -> QPoint:
        size = self.callout.size()
        bounds = self.rect().adjusted(GAP, GAP, -GAP, -GAP)
        if not self.holes:
            return QPoint(
                bounds.center().x() - size.width() // 2, bounds.center().y() - size.height() // 2
            )
        box = QRect(self.holes[0])
        for hole in self.holes[1:]:
            box |= hole

        def clamp(x: int, y: int) -> QRect:
            x = max(bounds.left(), min(x, bounds.right() - size.width()))
            y = max(bounds.top(), min(y, bounds.bottom() - size.height()))
            return QRect(QPoint(x, y), size)

        for candidate in (
            clamp(box.right() + GAP, box.top()),
            clamp(box.left() - GAP - size.width(), box.top()),
            clamp(box.left(), box.bottom() + GAP),
            clamp(box.left(), box.top() - GAP - size.height()),
        ):
            if not any(candidate.intersects(hole) for hole in self.holes):
                return candidate.topLeft()
        # Large targets such as the preview: sit in a corner over the dimmed side.
        corner = clamp(bounds.right(), bounds.bottom())
        if corner.intersects(box):
            corner = clamp(bounds.left(), bounds.bottom())
        return corner.topLeft()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.main and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.main.rect())
            self.holes = []
            self.poll()
        return False

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QPainterPath()
        area.addRect(QRectF(self.rect()))
        holes = QPainterPath()
        for hole in self.holes:
            holes.addRoundedRect(QRectF(hole), 6, 6)
        painter.fillPath(area.subtracted(holes), DIM)
        painter.setPen(QPen(ACCENT, 3))
        for hole in self.holes:
            painter.drawRoundedRect(QRectF(hole).adjusted(-1.5, -1.5, 1.5, 1.5), 7, 7)

    # The dimmed area swallows input so only highlighted controls react.
    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.accept()
