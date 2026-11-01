"""Standalone DM workspace; no campaign dependencies."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QSignalBlocker, QSize, Qt, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import model as bm
from .controller import Controller, screen_key
from .model import filter_maps
from .session import MapSession
from .settings import QtStore, Settings, Store
from .view import MapPreview

ROLE = Qt.ItemDataRole.UserRole
BRUSH_MIN = 1.0
BRUSH_MAX = 250.0


class SliderField(QWidget):
    """Slider with a linked number box; the number box stays the source of truth."""

    def __init__(self, spin: QSpinBox | QDoubleSpinBox, minimum: float, maximum: float) -> None:
        super().__init__()
        self.spin = spin
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(minimum), round(maximum))
        self.slider.setToolTip(spin.toolTip())
        self.slider.setAccessibleName(spin.toolTip())
        spin.setFixedWidth(112)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider, 1)
        layout.addWidget(spin)
        self.slider.valueChanged.connect(self._slider_moved)
        spin.valueChanged.connect(self.refresh)
        self.refresh()

    def _slider_moved(self, value: int) -> None:
        self.spin.setValue(value)
        # The number box may clamp (e.g. inner radius limited by outer radius).
        self.refresh()

    def refresh(self, *_: object) -> None:
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(self.spin.value()))

    def set_maximum(self, maximum: float) -> None:
        with QSignalBlocker(self.spin), QSignalBlocker(self.slider):
            if isinstance(self.spin, QDoubleSpinBox):
                self.spin.setMaximum(maximum)
            else:
                self.spin.setMaximum(math.floor(maximum))
            self.slider.setMaximum(max(self.slider.minimum(), math.ceil(maximum)))


TOOLS = (
    ("pan", "Pan", "Pan: click or drag to recenter the image. Right-drag always pans."),
    ("hide", "Add fog", "Brush add fog: increases fog toward the target opacity."),
    ("reveal", "Remove fog", "Brush remove fog: reduces fog toward the target opacity."),
)


def tool_icon(kind: str, color: QColor) -> QIcon:
    """Draws theme-coloured tool icons so packaging needs no image assets."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if kind == "pan":
        painter.drawLine(32, 8, 32, 56)
        painter.drawLine(8, 32, 56, 32)
        for tip, a, b in (
            ((32, 6), (24, 15), (40, 15)),
            ((32, 58), (24, 49), (40, 49)),
            ((6, 32), (15, 24), (15, 40)),
            ((58, 32), (49, 24), (49, 40)),
        ):
            path = QPainterPath(QPointF(*a))
            path.lineTo(QPointF(*tip))
            path.lineTo(QPointF(*b))
            painter.drawPath(path)
    else:
        if kind == "hide":
            painter.setBrush(QColor(color.red(), color.green(), color.blue(), 150))
        else:
            painter.setPen(QPen(color, 4, Qt.PenStyle.DashLine))
        painter.drawEllipse(QPointF(22, 42), 17, 17)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(56, 8, 38, 26)
        painter.setPen(pen)
        painter.drawLine(48, 46, 60, 46)
        if kind == "hide":
            painter.drawLine(54, 40, 54, 52)
    painter.end()
    return QIcon(pixmap)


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
        self._paths: tuple[str, ...] = ()
        self._build()
        self.session.changed.connect(self.sync)
        self.controller.library_changed.connect(self.refresh)
        self.controller.screens_changed.connect(self.refresh_screens)
        self.refresh_screens()
        self.sync()
        if restore:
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
        root = QWidget()
        layout = QVBoxLayout(root)
        splitter = QSplitter()
        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        library = QGroupBox("Maps folder")
        library_layout = QVBoxLayout(library)
        self.folder_label = QLabel("Choose a local folder containing PNG / WebP maps.")
        self.folder_label.setWordWrap(True)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter maps...")
        self.filter_edit.setClearButtonEnabled(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(150)
        buttons = QHBoxLayout()
        for label, action in (
            ("Choose folder", self.choose_folder),
            ("Refresh", self.refresh),
            ("Open folder", self.open_folder),
        ):
            button = QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        self.prepare_button = QPushButton("Prepare privately")
        self.prepare_button.clicked.connect(self.prepare_selected)
        library_layout.addWidget(self.folder_label)
        library_layout.addWidget(self.filter_edit)
        library_layout.addWidget(self.tree)
        library_layout.addLayout(buttons)
        library_layout.addWidget(self.prepare_button)
        controls_layout.addWidget(library)

        display = QGroupBox("Player display and physical calibration")
        display_form = QFormLayout(display)
        self.screen_combo = QComboBox()
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(10, 1000)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" cm")
        self.width_spin.setValue(self.settings.width_cm())
        self.width_spin.setToolTip("Measure the visible picture width, not the bezel or diagonal.")
        display_form.addRow("Screen", self.screen_combo)
        display_form.addRow("Picture width", self.width_spin)
        ruler = QPushButton("Show ruler on player display")
        ruler.setToolTip("Shows the calibration ruler on the selected screen immediately.")
        ruler.clicked.connect(self.controller.show_ruler)
        display_form.addRow(ruler)
        note = QLabel(
            "Use native resolution and disable overscan. Show the ruler, then measure "
            "10 cells = 25.4 cm on the player screen. A different TV needs its width checked."
        )
        note.setWordWrap(True)
        display_form.addRow(note)
        controls_layout.addWidget(display)

        grid = QGroupBox("Grid and view")
        self.grid_group = grid
        grid_layout = QVBoxLayout(grid)
        zoom_row = QHBoxLayout()
        for label, action in (
            ("Zoom -", lambda: self.session.zoom(-1)),
            ("Zoom +", lambda: self.session.zoom(1)),
            ("Fit", self.session.fit),
        ):
            button = QPushButton(label)
            button.clicked.connect(action)
            zoom_row.addWidget(button)
        grid_layout.addLayout(zoom_row)
        self.zoom_label = QLabel()
        grid_layout.addWidget(self.zoom_label)
        cells = QHBoxLayout()
        for label, action in (
            ("Cells -", lambda: self.session.cell(-1)),
            ("Cells +", lambda: self.session.cell(1)),
            ("1 inch", self.session.reset_cell),
        ):
            button = QPushButton(label)
            button.clicked.connect(action)
            cells.addWidget(button)
        grid_layout.addLayout(cells)
        self.cell_label = QLabel()
        self.cell_label.setWordWrap(True)
        grid_layout.addWidget(self.cell_label)
        self.grid_check = QCheckBox("Show square grid")
        self.grid_check.toggled.connect(self.session.set_grid)
        grid_layout.addWidget(self.grid_check)
        grid_form = QFormLayout()
        color_button = QPushButton("Grid color...")
        color_button.clicked.connect(self.choose_color)
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSuffix(" %")
        self.opacity_spin.valueChanged.connect(self.set_grid_opacity)
        grid_form.addRow(color_button)
        grid_form.addRow("Grid opacity", self.opacity_spin)
        self.offset_fields: dict[str, SliderField] = {}
        self.offset_spins: dict[str, QDoubleSpinBox] = {}
        for axis, label in (("x", "Grid offset X"), ("y", "Grid offset Y")):
            spin = QDoubleSpinBox()
            self.offset_spins[axis] = spin
            spin.setDecimals(1)
            spin.setRange(0, bm.MAX_CELL_PX)
            spin.setSuffix(" px")
            spin.setToolTip(
                f"Shift the grid {'right' if axis == 'x' else 'down'} to align it with the "
                "map. 0 to one cell; saved per map."
            )
            spin.valueChanged.connect(self.set_grid_offset)
            self.offset_fields[axis] = SliderField(spin, 0, bm.MAX_CELL_PX)
            grid_form.addRow(label, self.offset_fields[axis])
        grid_layout.addLayout(grid_form)
        controls_layout.addWidget(grid)

        fog = QGroupBox("Transient fog of war")
        self.fog_group = fog
        fog_form = QFormLayout(fog)
        self.fog_check = QCheckBox("Enable fog (resets to full black)")
        self.fog_check.setToolTip("OFF reveals the full shared map; ON resets it to black.")
        self.fog_check.toggled.connect(self.session.set_fog)
        self.tool_bar = QToolBar("Preview tools")
        self.tool_bar.setIconSize(QSize(24, 24))
        self.tool_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_actions: dict[str, QAction] = {}
        icon_color = self.palette().color(QPalette.ColorRole.WindowText)
        for key, name, tip in TOOLS:
            tool_action = QAction(tool_icon(key, icon_color), name, self)
            tool_action.setCheckable(True)
            tool_action.setToolTip(tip)
            tool_action.triggered.connect(lambda _=False, key=key: self.set_tool(key))
            self.tool_group.addAction(tool_action)
            self.tool_bar.addAction(tool_action)
            self.tool_actions[key] = tool_action
        self.outer_radius_spin = QDoubleSpinBox()
        self.outer_radius_spin.setRange(BRUSH_MIN, BRUSH_MAX)
        self.outer_radius_spin.setDecimals(1)
        self.outer_radius_spin.setValue(40)
        self.outer_radius_spin.setSuffix(" px")
        self.outer_radius_spin.setToolTip("No effect at this radius or beyond it (image pixels).")
        self.outer_radius_spin.valueChanged.connect(self.set_outer_radius)
        self.inner_radius_spin = QDoubleSpinBox()
        self.inner_radius_spin.setRange(BRUSH_MIN, 40)
        self.inner_radius_spin.setDecimals(1)
        self.inner_radius_spin.setValue(40)
        self.inner_radius_spin.setSuffix(" px")
        self.inner_radius_spin.setToolTip(
            "Hard core at the inner target inside this radius (image pixels). "
            "Equal inner/outer radii give a hard edge."
        )
        self.inner_radius_spin.valueChanged.connect(self.set_inner_radius)
        self.feather_label = QLabel()
        self.target_opacity_spin = QSpinBox()
        self.target_opacity_spin.setRange(0, 100)
        self.target_opacity_spin.setSuffix(" %")
        self.target_opacity_spin.setToolTip(
            "Inner (hard core) player fog target: 0% clear, 50% dim, 100% black. Remove "
            "fog only reduces toward the target; Add fog only increases toward it."
        )
        self.target_opacity_spin.valueChanged.connect(self.set_target_opacity)
        self.outer_target_spin = QSpinBox()
        self.outer_target_spin.setRange(0, 100)
        self.outer_target_spin.setSuffix(" %")
        self.outer_target_spin.setToolTip(
            "Soft band target: between the radii the change follows a smoothstep from none at "
            "the outer radius to this opacity at the inner radius. Overlapping passes do not "
            "build up opacity."
        )
        self.outer_target_spin.valueChanged.connect(self.set_outer_target_opacity)
        self.dm_opacity_spin = QSpinBox()
        self.dm_opacity_spin.setRange(0, 100)
        self.dm_opacity_spin.setValue(50)
        self.dm_opacity_spin.setSuffix(" %")
        self.dm_opacity_spin.valueChanged.connect(self.session.set_dm_opacity)
        self.brush_fields = {
            "outer": SliderField(self.outer_radius_spin, BRUSH_MIN, BRUSH_MAX),
            "inner": SliderField(self.inner_radius_spin, BRUSH_MIN, BRUSH_MAX),
            "inner_target": SliderField(self.target_opacity_spin, 0, 100),
            "outer_target": SliderField(self.outer_target_spin, 0, 100),
        }
        self.dm_opacity_field = SliderField(self.dm_opacity_spin, 0, 100)
        fog_form.addRow(self.fog_check)
        fog_form.addRow("Brush outer radius", self.brush_fields["outer"])
        fog_form.addRow("Brush inner radius", self.brush_fields["inner"])
        fog_form.addRow("Feather width", self.feather_label)
        fog_form.addRow("Inner target opacity", self.brush_fields["inner_target"])
        fog_form.addRow("Outer band target opacity", self.brush_fields["outer_target"])
        fog_form.addRow("DM fog opacity only", self.dm_opacity_field)
        controls_layout.addWidget(fog)
        controls_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls)
        scroll.setMinimumWidth(370)
        splitter.addWidget(scroll)

        presentation = QWidget()
        presentation_layout = QVBoxLayout(presentation)
        self.map_label = QLabel("No map prepared.")
        self.map_label.setWordWrap(True)
        self.show_button = QPushButton("Show on player display")
        self.show_button.clicked.connect(self.controller.show)
        self.close_button = QPushButton("Close map / discard fog")
        self.close_button.clicked.connect(self.controller.close_map)
        presentation_layout.addWidget(self.map_label)
        presentation_layout.addWidget(self.show_button)
        presentation_layout.addWidget(self.tool_bar)
        presentation_layout.addWidget(self.preview, 1)
        presentation_layout.addWidget(
            QLabel("Preview: right-drag always pans; left button uses the selected tool.")
        )
        presentation_layout.addWidget(self.close_button)
        splitter.addWidget(presentation)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.log)
        self.setCentralWidget(root)
        self.filter_edit.textChanged.connect(self.fill_tree)
        self.tree.itemActivated.connect(lambda *_: self.prepare_selected())
        self.screen_combo.activated.connect(self.select_screen)
        self.width_spin.editingFinished.connect(
            lambda: self.controller.apply_width(self.width_spin.value())
        )

        menu = self.menuBar().addMenu("&Battlemap")
        for label, menu_action in (
            ("Choose maps folder...", self.choose_folder),
            ("Prepare selected map", self.prepare_selected),
            ("Show on player display", self.controller.show),
            ("Close map", self.controller.close_map),
        ):
            entry = menu.addAction(label)
            entry.triggered.connect(menu_action)
        self.grid_action = QAction("Show grid", self)
        self.grid_action.setCheckable(True)
        self.grid_action.setShortcut("Ctrl+G")
        self.grid_action.toggled.connect(self.session.set_grid)
        menu.addAction(self.grid_action)
        help_menu = self.menuBar().addMenu("&Help")
        guide = help_menu.addAction("Usage and calibration")
        guide.triggered.connect(self.show_help)
        for widget, name in (
            (self.preview, "Private DM map preview"),
            (self.fog_check, "Fog; enabling resets to black"),
            (self.tool_bar, "DM preview tools"),
            (self.dm_opacity_spin, "DM fog opacity; player fog always opaque"),
        ):
            widget.setAccessibleName(name)

    def show_help(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(
            self,
            "Battlemap Manager",
            "Choose a folder with PNG/WebP maps. Prepare privately, enable fog if needed, "
            "then Show. Replacement blacks out players until Show is pressed again.\n\n"
            "Picture width is the visible screen area in cm. Default cells are 2.54 cm. "
            "Zoom scales the image only. Show ruler on player display; its 10-cell span "
            "must measure 25.4 cm (within 2 mm after calibration).\n\n"
            "Player keys: +/- zoom, [/] cells, arrows pan, F fit, G grid, Esc close. "
            "Mouse drag pans; wheel zooms.\n\n"
            "DM preview toolbar: Pan, Brush add fog, Brush remove fog. Left button uses "
            "the selected tool; right-drag always pans.\n\n"
            "Fog is temporary and discarded on close/replacement/exit. DM opacity does "
            "not affect players. Inside the inner radius the brush is hard and sets the "
            "inner target opacity. Between the inner and outer radius it fades with a "
            "smoothstep from no change at the outer edge to the outer band target. Equal "
            "targets give one soft brush; e.g. Remove fog inner 0% and outer 50% gives a clear "
            "core with a soft dim ring. Opacity: 0% clear, 50% dim, 100% black. Remove fog "
            "only reduces fog and Add fog only increases it.\n\n"
            "Disconnection hides output; Show is required again.\n\n"
            "Overlay architecture is available to developers; this release has no "
            "effect/text creation tools.",
        )

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose maps folder")
        if folder:
            self.controller.set_library(Path(folder))

    def open_folder(self) -> None:
        library = self.controller.library
        if library is None:
            self.report("Choose a maps folder first.")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(library.folder))):
            self.report("Windows could not open the maps folder.")

    def refresh(self) -> None:
        library = self.controller.library
        if library is None:
            self._paths = ()
        else:
            self.folder_label.setText(str(library.folder))
            try:
                self._paths = library.list_maps()
            except OSError as exc:
                self._paths = ()
                self.report(f"Library could not be read: {exc}")
            if not self._paths:
                self.report("No PNG/WebP maps found. Add files in this folder and Refresh.")
        self.fill_tree()

    def fill_tree(self, *_: object) -> None:
        self.tree.clear()
        folders: dict[str, QTreeWidgetItem] = {}
        for path in filter_maps(self._paths, self.filter_edit.text()):
            parts = path.split("/")
            parent: QTreeWidgetItem | None = None
            for index, part in enumerate(parts[:-1]):
                prefix = "/".join(parts[: index + 1])
                if prefix not in folders:
                    item = QTreeWidgetItem([part])
                    if parent is None:
                        self.tree.addTopLevelItem(item)
                    else:
                        parent.addChild(item)
                    item.setExpanded(True)
                    folders[prefix] = item
                parent = folders[prefix]
            item = QTreeWidgetItem([parts[-1]])
            item.setData(0, ROLE, path)
            item.setToolTip(0, path)
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)

    def prepare_selected(self) -> None:
        item = self.tree.currentItem()
        value: object = None if item is None else item.data(0, ROLE)
        if isinstance(value, str):
            self.controller.prepare(value)
        else:
            self.report("Select an image, not a folder, to prepare.")

    def refresh_screens(self) -> None:
        with QSignalBlocker(self.screen_combo):
            self.screen_combo.clear()
            self.screen_combo.addItem("Automatic (another screen)", "auto")
            self.screen_combo.addItem("In a window", "window")
            for screen in QGuiApplication.screens():
                geometry = screen.geometry()
                self.screen_combo.addItem(
                    f"{screen.name()} ({geometry.width()} x {geometry.height()} logical px)",
                    screen_key(screen),
                )
            index = self.screen_combo.findData(self.settings.text("screen", "auto"))
            self.screen_combo.setCurrentIndex(max(0, index))

    def select_screen(self, index: int) -> None:
        preference: object = self.screen_combo.itemData(index)
        if isinstance(preference, str):
            self.controller.select_screen(preference)

    def set_tool(self, tool: str) -> None:
        if tool != "pan" and not self.session.fog_enabled:
            tool = "pan"
        self.session.tool = tool
        self.session.changed.emit()

    def set_outer_radius(self, value: float) -> None:
        self.session.set_brush_radii(min(self.session.brush_inner_radius, value), value)

    def set_inner_radius(self, value: float) -> None:
        self.session.set_brush_radii(value, self.session.brush_outer_radius)

    def set_target_opacity(self, value: int) -> None:
        self.session.set_target_opacity(value, reveal=self.session.tool == "reveal")

    def set_grid_offset(self, *_: object) -> None:
        self.session.set_grid_offset(self.offset_spins["x"].value(), self.offset_spins["y"].value())

    def set_outer_target_opacity(self, value: int) -> None:
        self.session.set_target_opacity(value, reveal=self.session.tool == "reveal", outer=True)

    def choose_color(self) -> None:
        current = QColor(self.settings.grid_color())
        color = QColorDialog.getColor(current, self, "Grid color")
        if color.isValid():
            color.setAlpha(current.alpha())
            self.apply_color(color)

    def apply_color(self, color: QColor) -> None:
        if self.settings.set("grid_color", color.name(QColor.NameFormat.HexArgb)):
            if self.controller.window is not None:
                self.controller.window.canvas.grid_color = self.settings.grid_color()
            self.session.changed.emit()

    def set_grid_opacity(self, value: int) -> None:
        color = QColor(self.settings.grid_color())
        color.setAlpha(round(value * 255 / 100))
        self.apply_color(color)

    def sync(self) -> None:
        view = self.session.view
        ready = view is not None
        ruler = self.controller.ruler
        self.grid_group.setEnabled(ready and not ruler)
        self.fog_group.setEnabled(ready and not ruler)
        self.show_button.setEnabled(ready and not self.session.presentation_blocked)
        self.close_button.setEnabled(ready)
        self.grid_action.setEnabled(ready and not ruler)
        self.grid_check.setEnabled(ready and not ruler)
        self.fog_check.setEnabled(ready and not ruler)
        self.tool_bar.setEnabled(ready and not ruler)
        for key, tool_action in self.tool_actions.items():
            tool_action.setEnabled(key == "pan" or self.session.fog_enabled)
        painting = ready and self.session.fog_enabled and self.session.tool != "pan" and not ruler
        for field in self.brush_fields.values():
            field.setEnabled(painting)
        with QSignalBlocker(self.outer_radius_spin):
            self.outer_radius_spin.setValue(self.session.brush_outer_radius)
        with QSignalBlocker(self.inner_radius_spin):
            self.inner_radius_spin.setMaximum(self.session.brush_outer_radius)
            self.inner_radius_spin.setValue(self.session.brush_inner_radius)
        self.feather_label.setText(
            f"{self.session.brush_outer_radius - self.session.brush_inner_radius:.1f} image px"
        )
        reveal = self.session.tool == "reveal"
        with QSignalBlocker(self.target_opacity_spin):
            self.target_opacity_spin.setValue(
                self.session.reveal_opacity if reveal else self.session.hide_opacity
            )
        with QSignalBlocker(self.outer_target_spin):
            self.outer_target_spin.setValue(
                self.session.reveal_outer_opacity if reveal else self.session.hide_outer_opacity
            )
        for widget, value in (
            (self.grid_check, bool(view and view.grid)),
            (self.grid_action, bool(view and view.grid)),
            (self.fog_check, self.session.fog_enabled),
        ):
            with QSignalBlocker(widget):
                widget.setChecked(value)
        self.tool_actions[self.session.tool].setChecked(True)
        with QSignalBlocker(self.dm_opacity_spin):
            self.dm_opacity_spin.setValue(self.session.dm_opacity)
        for field in (*self.brush_fields.values(), self.dm_opacity_field):
            field.refresh()
        with QSignalBlocker(self.opacity_spin):
            self.opacity_spin.setValue(
                round(QColor(self.settings.grid_color()).alpha() * 100 / 255)
            )
        if view is not None:
            self.zoom_label.setText(f"Image zoom: {view.zoom * 100:.1f}%")
            cm = view.cell_px / self.session.geometry.px_per_cm
            self.cell_label.setText(f"Cell: {cm:.3f} cm ({view.cell_px:.2f} logical px)")
            for axis, fraction in (("x", view.grid_offset_x), ("y", view.grid_offset_y)):
                field, spin = self.offset_fields[axis], self.offset_spins[axis]
                field.set_maximum(round(view.cell_px, 1))
                with QSignalBlocker(spin):
                    spin.setValue(fraction * view.cell_px)
                field.refresh()
        else:
            self.zoom_label.clear()
            self.cell_label.clear()
        state = (
            "BLOCKED - output black"
            if self.session.presentation_blocked
            else "SHARED"
            if self.session.shared
            else "PRIVATE"
        )
        self.map_label.setText(f"{state}: {self.session.path}" if ready else "No map prepared.")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings.set("window_geometry", self.saveGeometry())
        self.controller.close_map()
        super().closeEvent(event)
