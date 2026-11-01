"""Library and native display lifecycle; all publication is explicit."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap, QScreen
from PySide6.QtWidgets import QWidget

from .library import FolderLibrary
from .model import DisplayGeometry, Size
from .session import MapSession, read_image
from .view import BattleMapWindow, MapPreview


def screen_key(screen: QScreen) -> str:
    return "|".join((screen.name(), screen.manufacturer(), screen.model(), screen.serialNumber()))


def choose_screen(
    screens: Sequence[QScreen], preference: str, main: QScreen | None
) -> QScreen | None:
    if preference == "window":
        return None
    if preference != "auto":
        chosen = next((s for s in screens if screen_key(s) == preference), None)
        if chosen is not None:
            return chosen
    return next((s for s in screens if s is not main), None)


class Controller(QObject):
    library_changed = Signal()
    screens_changed = Signal()

    def __init__(
        self,
        session: MapSession,
        preview: MapPreview,
        parent: QWidget,
        report: Callable[[str], None],
    ) -> None:
        super().__init__(parent)
        self.session, self.preview, self.owner, self.report = session, preview, parent, report
        self.library: FolderLibrary | None = None
        self.window: BattleMapWindow | None = None
        self.output_screen: QScreen | None = None
        self._positioning = False
        self._watched: list[QScreen] = []
        self.ruler = False
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.screenAdded.connect(self._screen_added)
            app.screenRemoved.connect(self._screen_removed)
        for screen in QGuiApplication.screens():
            self._watch(screen)

    def _watch(self, screen: QScreen) -> None:
        if screen in self._watched:
            return
        self._watched.append(screen)
        screen.geometryChanged.connect(self._geometry_changed)
        screen.logicalDotsPerInchChanged.connect(self._geometry_changed)
        screen.physicalDotsPerInchChanged.connect(self._geometry_changed)

    def _geometry_changed(self, *_: object) -> None:
        if self._positioning:
            return
        if self.output_screen is not None:
            self._calibrate(self.output_screen)
        elif self.window is None:
            self._calibrate(self.target())
        self.screens_changed.emit()

    def _screen_added(self, screen: QScreen) -> None:
        self._watch(screen)
        self.screens_changed.emit()

    def _screen_removed(self, screen: QScreen) -> None:
        if self.output_screen is screen:
            self.suspend()
        self._watched = [s for s in self._watched if s is not screen]
        self.screens_changed.emit()

    def suspend(self) -> None:
        self.session.blackout()
        if self.window is not None:
            self.window.canvas.repaint()
            self.window.hide()
        self.output_screen = None
        self.report(
            "Player display disconnected or moved unexpectedly. Output is hidden. "
            "Select a display and press Show again."
        )

    def _window_screen_changed(self, screen: QScreen) -> None:
        if self._positioning:
            return
        if self.output_screen is not None and self.output_screen is not screen:
            self.suspend()

    def target(self) -> QScreen | None:
        return choose_screen(
            QGuiApplication.screens(),
            self.session.settings.text("screen", "auto"),
            self.owner.screen(),
        )

    def _display_geometry(self, target: QScreen | None) -> DisplayGeometry:
        screen = target or self.owner.screen()
        if screen is None:
            raise RuntimeError("No screen is available for calibration.")
        return DisplayGeometry(screen.geometry().width(), self.session.settings.width_cm())

    def _calibrate(self, target: QScreen | None, *, reset: bool = False) -> None:
        self.session.calibrate(self._display_geometry(target), reset=reset)

    def set_library(self, folder: Path) -> bool:
        try:
            library = FolderLibrary(folder)
            library.list_maps()
        except OSError as exc:
            self.report(f"Cannot open library: {exc}")
            return False
        self.close_map()
        self.library = library
        self.session.settings.set("library", str(library.folder))
        self.library_changed.emit()
        return True

    def prepare(self, ref: str) -> bool:
        if self.library is None:
            self.report("Choose a maps folder first.")
            return False
        try:
            pixmap = read_image(self.library.file_path(ref))
        except (OSError, ValueError, MemoryError) as exc:
            self.report(f"Map '{ref}' cannot be prepared: {exc}")
            return False
        self.session.blackout()
        if self.window is not None:
            self.window.canvas.repaint()
        self.ruler = False
        self.preview.ruler = False
        if self.window is not None:
            self.window.canvas.ruler = False
        target = self.target()
        viewport = (
            Size(target.geometry().width(), target.geometry().height())
            if target is not None
            else self.session.viewport
        )
        self.session.prepare(
            ref,
            pixmap,
            self.library.key,
            geometry=self._display_geometry(target),
            viewport=viewport,
        )
        return True

    def prepare_ruler(self) -> bool:
        self.session.blackout()
        if self.window is not None:
            self.window.canvas.repaint()
        pixmap = QPixmap(960, 540)
        if pixmap.isNull():
            self.session.fail("Calibration ruler allocation failed. Player output is black.")
            return False
        pixmap.fill(Qt.GlobalColor.black)
        self.ruler = True
        self.preview.ruler = True
        if self.window is not None:
            self.window.canvas.ruler = True
        self.session.prepare(
            "Calibration ruler (25.4 cm)",
            pixmap,
            "",
            geometry=self._display_geometry(self.target()),
        )
        self.session.set_grid(False)
        return True

    def show_ruler(self) -> bool:
        # The ruler contains no secrets, so it is published immediately for measuring.
        return self.prepare_ruler() and self.show()

    def show(self) -> bool:
        if self.session.pixmap is None or self.session.presentation_blocked:
            return self.session.publish()
        self.session.blackout()
        self._positioning = True
        try:
            if self.window is None:
                self.window = BattleMapWindow(self.session, self.session.settings.grid_color())
                self.window.canvas.grid_width = self.session.settings.grid_width()
                self.window.closed.connect(self._closed)
                self.window.winId()
                handle = self.window.windowHandle()
                if handle is None:
                    raise RuntimeError("Player window could not acquire a native handle.")
                handle.screenChanged.connect(self._window_screen_changed)
            window = self.window
            target = self.target()
            self._calibrate(target)
            window.canvas.ruler = self.ruler
            window.setWindowTitle(f"Battlemap - {self.session.path}")
            window.setWindowFlag(Qt.WindowType.FramelessWindowHint, target is not None)
            handle = window.windowHandle()
            if target is not None:
                if handle is not None:
                    handle.setScreen(target)
                window.setGeometry(target.geometry())
                window.showFullScreen()
            else:
                window.showNormal()
            self.output_screen = target or window.screen()
            if self.output_screen is not None:
                self._calibrate(self.output_screen)
            self.session.set_viewport(Size(window.canvas.width(), window.canvas.height()))
            window.canvas.repaint()
            window.raise_()
        except (RuntimeError, MemoryError) as exc:
            if self.window is not None:
                self.window.hide()
            self.session.fail(f"Player display could not be opened: {exc}")
            return False
        finally:
            self._positioning = False
        return self.session.publish()

    def _closed(self) -> None:
        window, self.window = self.window, None
        if window is not None:
            window.deleteLater()
        self.output_screen = None
        self.ruler = False
        self.preview.ruler = False
        self.session.clear()

    def close_map(self) -> None:
        if self.window is not None:
            self.window.close()
        else:
            self.ruler = False
            self.preview.ruler = False
            self.session.clear()

    def apply_width(self, width: float) -> None:
        DisplayGeometry(1920, width)
        if self.session.settings.set("picture_width_cm", str(width)):
            self._calibrate(self.output_screen or self.target(), reset=True)

    def select_screen(self, preference: str) -> None:
        if self.session.settings.set("screen", preference):
            if self.session.shared:
                self.show()
            else:
                self._calibrate(self.target())
