"""Standalone DM workspace; no campaign dependencies.

The window only composes the widget families in :mod:`battlemap_manager.ui` and keeps
them in sync with the session.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .controller import Controller
from .session import MapSession
from .settings import QtStore, Settings, Store
from .shapes import is_shape_tool
from .ui.display_panel import DisplayPanel
from .ui.export_dialog import Exporter
from .ui.fog_panel import BRUSH_MAX, BRUSH_MIN, FogPanel
from .ui.grid_panel import GridPanel
from .ui.help_dialog import HelpDialog
from .ui.library_panel import ROLE, LibraryPanel
from .ui.presentation_panel import PresentationPanel
from .ui.shape_panel import ShapePanel
from .ui.toolbar import TOOLS, tool_icon
from .ui.tutorial import Tutorial
from .ui.widgets import CollapsibleSection, SliderField
from .view import MapPreview

__all__ = ["BRUSH_MAX", "BRUSH_MIN", "ROLE", "TOOLS", "MainWindow", "SliderField", "tool_icon"]

TUTORIAL_DONE = "tutorial_done"

HELP_TEXT = (
    "Choose a folder with PNG, WebP or JPEG maps. Prepare privately, enable fog if needed, "
    "then Show. Replacement blacks out players until Show is pressed again.\n\n"
    "Picture width is the visible screen area in cm. Default cells are 2.54 cm. "
    "Zoom scales the image only. Grid line width (1-10 px) thickens the player grid. "
    "Show ruler on player display; its 10-cell span "
    "must measure 25.4 cm (within 2 mm after calibration).\n\n"
    "Player keys: +/- zoom, [/] cells, arrows pan, F fit, G grid, Esc close. "
    "Mouse drag pans; wheel zooms.\n\n"
    "DM preview toolbar: Pan, Add fog and Remove fog, then the shape tools. The left "
    "button uses the selected tool; right-drag always pans.\n\n"
    "The curved arrows rotate the map, fog, grid and shapes 90 degrees clockwise or "
    "counterclockwise without changing zoom or physical cell size. Fit fits the rotated "
    "map. Grid offsets use map-local X/Y axes and rotate with it. Preparing a map resets "
    "rotation. Keep DM preview upright is on by default: the DM map stays upright and "
    "the yellow outline follows the player view. Uncheck it to rotate with the players. "
    "This preference is remembered and never changes the player view.\n\n"
    "Battlemap > Export map as PNG saves the whole map at its original resolution in the "
    "current rotation, with the grid (if shown) and shapes drawn as players see them and, "
    "optionally, the fog. Zoom and pan do not matter. The PNG records one grid cell per "
    "inch for viewers and printers that use it. The original map file is never "
    "overwritten. Show the PNG offline in any image viewer.\n\n"
    "Fog is temporary and discarded on close/replacement/exit. DM opacity does "
    "not affect players. Inside the inner radius the brush is hard and sets the "
    "inner target opacity. Between the inner and outer radius it fades with a "
    "smoothstep from no change at the outer edge to the outer band target. Equal "
    "targets give one soft brush; e.g. Remove fog inner 0% and outer 50% gives a clear "
    "core with a soft dim ring. Opacity: 0% clear, 50% dim, 100% black. Remove fog "
    "only reduces fog and Add fog only increases it.\n\n"
    "Shapes are available while the map is shown. Circle: click a cell for the center, "
    "then move out and click to set the radius; the diameter is always a whole number "
    "of cells, so a circle fits inside one cell. Square: click one corner, then the "
    "opposite corner, both on grid lines; hold Shift for an exact square. Dragging "
    "from the first point places a shape in one gesture. A new shape stays selected: "
    "Select clicks and drags it (whole cells), Edit size redraws it, Del removes it, "
    "and the Shapes panel sets its border width, colors and interior opacity. Esc "
    "steps back from a half-drawn shape. Remove all shapes has no undo. Shapes show "
    "on the player display and are discarded when the map changes or closes.\n\n"
    "Disconnection hides output; Show is required again.\n\n"
    "Click a panel title (e.g. Maps folder or Shapes) to collapse or expand it; "
    "Battlemap > Expand all / Collapse all panels does all at once. Collapsed panels "
    "are remembered.\n\n"
    "Help > Replay tutorial walks through every feature step by step. "
    "Battlemap > Reset settings to defaults forgets all saved preferences.\n\n"
    "Overlay architecture is available to developers (see the README); this release "
    "draws circles and squares and has no text or area-effect tools."
)


class MainWindow(QMainWindow):
    def __init__(self, store: Store | None = None, *, restore: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("Battlemap Manager")
        self.resize(1180, 780)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(100)
        self.log.setPlaceholderText("Errors and display notices appear here.")
        self.settings = Settings(store if store is not None else QtStore(), self.report)
        self.session = MapSession(self.settings, self)
        self.session.error.connect(self.report)
        self.preview = MapPreview(self.session)
        self.controller = Controller(self.session, self.preview, self, self.report)
        self.exporter = Exporter(self.controller, self, self.report)
        self.tutorial: Tutorial | None = None
        self._settings_reset = False
        self._last_tool = self.session.tool
        self._last_shape: str | None = None
        self._build()
        self.session.changed.connect(self.sync)
        self.session.shapes.changed.connect(self.sync)
        self.sync()
        if restore:
            collapsed = self.settings.collapsed_panels()
            for name, section in self.sections.items():
                if name in collapsed:
                    section.set_expanded(False)
            geometry = self.settings.window_geometry()
            if geometry is not None:
                self.restoreGeometry(geometry)
            folder = self.settings.folder()
            if folder is not None:
                self.controller.set_library(folder)

    def report(self, message: str) -> None:
        self.log.appendPlainText(message)
        self.statusBar().showMessage(message)

    def _build(self) -> None:
        self.library_panel = LibraryPanel(self.controller, self.report)
        self.display_panel = DisplayPanel(self.controller)
        self.grid_panel = GridPanel(self.controller)
        self.fog_panel = FogPanel(self.session)
        self.shape_panel = ShapePanel(self.session)
        self.presentation_panel = PresentationPanel(self.controller)
        self._alias_widgets()

        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        self.sections: dict[str, CollapsibleSection] = {}
        for name, panel in (
            ("maps", self.library_panel),
            ("display", self.display_panel),
            ("grid", self.grid_panel),
            ("fog", self.fog_panel),
            ("shapes", self.shape_panel),
        ):
            section = CollapsibleSection(panel)
            section.expanded_changed.connect(self._save_sections)
            self.sections[name] = section
            controls_layout.addWidget(section)
        controls_layout.addStretch()
        self.controls_scroll = QScrollArea()
        self.controls_scroll.setWidgetResizable(True)
        self.controls_scroll.setWidget(controls)
        self.controls_scroll.setMinimumWidth(370)
        splitter = QSplitter()
        splitter.addWidget(self.controls_scroll)
        splitter.addWidget(self.presentation_panel)
        splitter.setStretchFactor(1, 1)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.log)
        self.setCentralWidget(root)

        menu = self.menuBar().addMenu("&Battlemap")
        self.battlemap_menu = menu
        for label, menu_action in (
            ("Choose maps folder...", self.library_panel.choose_folder),
            ("Prepare selected map", self.library_panel.prepare_selected),
            ("Show on player display", self.controller.show),
            ("Close map", self.controller.close_map),
        ):
            entry = menu.addAction(label)
            entry.triggered.connect(menu_action)
        self.export_action = menu.addAction("Export map as PNG...")
        self.export_action.setToolTip(
            "Save the whole map at its original resolution with grid, shapes and optional fog."
        )
        self.export_action.triggered.connect(self.exporter.run)
        self.grid_action = QAction("Show grid", self)
        self.grid_action.setCheckable(True)
        self.grid_action.setShortcut("Ctrl+G")
        self.grid_action.toggled.connect(self.session.set_grid)
        menu.addAction(self.grid_action)
        menu.addSeparator()
        self.expand_all_action = menu.addAction("Expand all panels")
        self.expand_all_action.triggered.connect(lambda: self.set_all_sections(True))
        self.collapse_all_action = menu.addAction("Collapse all panels")
        self.collapse_all_action.triggered.connect(lambda: self.set_all_sections(False))
        menu.addSeparator()
        self.reset_action = menu.addAction("Reset settings to defaults...")
        self.reset_action.setToolTip(
            "Forget all saved preferences and close the application; start it again to use "
            "defaults."
        )
        self.reset_action.triggered.connect(self.reset_settings)
        self.help_menu = self.menuBar().addMenu("&Help")
        guide = self.help_menu.addAction("Usage and calibration")
        guide.triggered.connect(self.show_help)
        self.tutorial_action = self.help_menu.addAction("Replay tutorial")
        self.tutorial_action.triggered.connect(self.start_tutorial)

    def _alias_widgets(self) -> None:
        """Short names for frequently used controls (also used by tests and benchmarks)."""
        library, fog, grid = self.library_panel, self.fog_panel, self.grid_panel
        presentation = self.presentation_panel
        self.tree, self.filter_edit = library.tree, library.filter_edit
        self.prepare_button = library.prepare_button
        self.screen_combo = self.display_panel.screen_combo
        self.width_spin = self.display_panel.width_spin
        self.grid_check, self.opacity_spin = grid.grid_check, grid.opacity_spin
        self.offset_fields, self.offset_spins = grid.offset_fields, grid.offset_spins
        self.fog_check, self.brush_fields = fog.fog_check, fog.brush_fields
        self.outer_radius_spin, self.inner_radius_spin = (
            fog.outer_radius_spin,
            fog.inner_radius_spin,
        )
        self.target_opacity_spin, self.outer_target_spin = (
            fog.target_opacity_spin,
            fog.outer_target_spin,
        )
        self.feather_label = fog.feather_label
        self.dm_opacity_spin, self.dm_opacity_field = fog.dm_opacity_spin, fog.dm_opacity_field
        self.show_button, self.close_button = presentation.show_button, presentation.close_button
        self.map_label = presentation.map_label
        self.tool_bar = presentation.tool_bar
        self.tool_actions = presentation.tool_bar.actions_by_tool

    def show_help(self) -> None:
        dialog = HelpDialog(HELP_TEXT, self)
        dialog.exec()
        dialog.deleteLater()

    def confirm(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def inform(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def reset_settings(self) -> bool:
        """Clears every saved preference, then closes so the next start uses defaults."""
        if not self.confirm(
            "Reset settings to defaults",
            "This forgets the maps folder, player screen, picture width, grid color, opacity "
            "and line width, window size, collapsed panels, DM preview orientation preference, "
            "the last export folder, the zoom/cell size/grid offset "
            "saved for each map, "
            "and shows the tutorial again on next start.\n\n"
            "Your map image files are not touched. The open map and its fog are closed and "
            "Battlemap Manager will close.\n\nReset all settings now?",
        ):
            return False
        # Ending the tour and closing the map both write settings, so do them first.
        if self.tutorial is not None:
            self.tutorial.finished.disconnect(self._tutorial_finished)
            self.tutorial.finish()
            self.tutorial = None
        self.controller.close_map()
        if not self.settings.reset():
            self.inform(
                "Reset settings to defaults",
                "The settings could not be reset. See the log for details.",
            )
            return False
        self._settings_reset = True
        self.inform(
            "Settings reset",
            "All settings were reset to defaults. Battlemap Manager will now close; start it "
            "again to continue.",
        )
        self.close()
        return True

    def start_tutorial(self) -> Tutorial:
        if self.tutorial is not None:
            self.tutorial.finish()
        tutorial = Tutorial(self)
        tutorial.finished.connect(self._tutorial_finished)
        self.tutorial = tutorial
        tutorial.start()
        return tutorial

    def start_tutorial_if_new(self) -> bool:
        if self.settings.get(TUTORIAL_DONE) is not None:
            return False
        self.start_tutorial()
        return True

    def _tutorial_finished(self) -> None:
        self.tutorial = None
        self.settings.set(TUTORIAL_DONE, "1")

    def set_tool(self, tool: str) -> None:
        self.tool_bar.set_tool(tool)

    def section_of(self, widget: QWidget) -> CollapsibleSection | None:
        for section in self.sections.values():
            if section.isAncestorOf(widget) or section is widget:
                return section
        return None

    def set_all_sections(self, expanded: bool) -> None:
        for section in self.sections.values():
            section.set_expanded(expanded)

    def _save_sections(self) -> None:
        self.settings.set_collapsed_panels(
            frozenset(name for name, section in self.sections.items() if not section.expanded)
        )

    def expand_to(self, widget: QWidget) -> bool:
        """Expands the collapsed panel holding ``widget``; says whether it changed anything."""
        section = self.section_of(widget)
        if section is None or section.expanded:
            return False
        section.set_expanded(True)
        # Lay out now so a following scroll sees the expanded panel's real geometry.
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        return True

    def reveal(self, widget: QWidget, *, expand: bool = True) -> bool:
        """Scrolls the controls column to ``widget`` if it lives there; says whether it did.

        A collapsed panel is expanded first, or with ``expand=False`` its header is shown
        instead so the user's choice to collapse it is respected.
        """
        scroll = self.controls_scroll
        controls = scroll.widget()
        if controls is None or not controls.isAncestorOf(widget):
            return False
        section = self.section_of(widget)
        if section is not None and not section.expanded:
            if expand:
                self.expand_to(widget)
            else:
                widget = section.header
        horizontal = scroll.horizontalScrollBar().value()
        scroll.ensureWidgetVisible(widget, 0, 30)
        scroll.horizontalScrollBar().setValue(horizontal)
        return True

    def _reveal_shapes(self) -> None:
        """Brings the Shapes panel into view when a shape tool or a shape was just chosen."""
        tool, shape = self.session.tool, self.session.shapes.selected_id
        chose_tool = tool != self._last_tool and is_shape_tool(tool)
        chose_shape = shape is not None and shape != self._last_shape
        self._last_tool, self._last_shape = tool, shape
        if chose_tool or chose_shape:
            self.reveal(self.shape_panel, expand=False)

    def sync(self) -> None:
        ready = self.session.view is not None
        ruler = self.controller.ruler
        editing = ready and not ruler
        self.grid_panel.sync(editing)
        self.fog_panel.sync(editing)
        self.shape_panel.sync(editing)
        self.presentation_panel.sync(ready, ruler)
        self.grid_action.setEnabled(editing)
        self.export_action.setEnabled(editing)
        self.grid_action.blockSignals(True)
        self.grid_action.setChecked(bool(self.session.view and self.session.view.grid))
        self.grid_action.blockSignals(False)
        self._reveal_shapes()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._settings_reset:
            self.settings.set("window_geometry", self.saveGeometry())
        self.controller.close_map()
        super().closeEvent(event)
