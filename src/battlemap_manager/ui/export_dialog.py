"""Battlemap > Export map as PNG: options dialog, file choice and reporting."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..controller import Controller
from ..export import export_size, render_map_export, save_png

EXPORT_FOLDER = "export_folder"


class ExportDialog(QDialog):
    def __init__(
        self, size: tuple[int, int], fog_available: bool, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export map as PNG")
        summary = QLabel(
            f"The whole map is saved at its original resolution, {size[0]} x {size[1]} "
            "pixels, in the current rotation, with the grid and shapes as players see them. "
            "Zoom and pan do not matter. Open the PNG in any image viewer to show it offline."
        )
        summary.setWordWrap(True)
        self.fog_check = QCheckBox("Include fog")
        self.fog_check.setChecked(fog_available)
        self.fog_check.setEnabled(fog_available)
        self.fog_check.setToolTip(
            "Hidden areas are black, as on the player display."
            if fog_available
            else "Fog is off for this map, so there is no fog to include."
        )
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Choose file...")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(summary)
        layout.addWidget(self.fog_check)
        layout.addWidget(self.buttons)
        self.setMinimumWidth(420)

    @property
    def include_fog(self) -> bool:
        return self.fog_check.isEnabled() and self.fog_check.isChecked()


class Exporter:
    """Runs the export flow; the questions are methods so they can be replaced in tests."""

    def __init__(
        self, controller: Controller, parent: QWidget, report: Callable[[str], None]
    ) -> None:
        self.controller, self.parent, self.report = controller, parent, report
        self.session = controller.session
        self.settings = self.session.settings

    @property
    def available(self) -> bool:
        return self.session.view is not None and not self.controller.ruler

    def run(self) -> bool:
        if not self.available:
            return False
        include_fog = self.ask_options()
        if include_fog is None:
            return False
        path = self.ask_path()
        return path is not None and self.export_to(path, include_fog=include_fog)

    def ask_options(self) -> bool | None:
        """Whether to include fog, or None when cancelled."""
        dialog = ExportDialog(export_size(self.session), self.session.fog_enabled, self.parent)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            return dialog.include_fog
        finally:
            dialog.deleteLater()

    def ask_path(self) -> Path | None:
        name, _ = QFileDialog.getSaveFileName(
            self.parent, "Export map as PNG", str(self.default_path()), "PNG image (*.png)"
        )
        if not name:
            return None
        path = Path(name)
        return path if path.suffix.lower() == ".png" else path.with_name(f"{path.name}.png")

    def source_path(self) -> Path | None:
        library, ref = self.controller.library, self.session.path
        if library is None or ref is None:
            return None
        try:
            return library.file_path(ref)
        except (OSError, ValueError):
            return None

    def default_path(self) -> Path:
        stem = PurePosixPath(self.session.path or "map").stem
        remembered = self.settings.text(EXPORT_FOLDER)
        source = self.source_path()
        if remembered and Path(remembered).is_dir():
            folder = Path(remembered)
        elif source is not None:
            folder = source.parent
        else:
            folder = Path.home()
        return folder / f"{stem}-export.png"

    def export_to(self, path: Path, *, include_fog: bool) -> bool:
        if not self.available:
            self.report("Prepare a map before exporting it.")
            return False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            image = render_map_export(
                self.session,
                self.settings.grid_color(),
                self.settings.grid_width(),
                include_fog=include_fog,
            )
            save_png(image, path, self.source_path())
        except (OSError, ValueError, MemoryError, RuntimeError) as exc:
            self.report(f"Export failed: {exc}")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.settings.set(EXPORT_FOLDER, str(path.parent))
        fog = "with fog" if include_fog and self.session.fog_enabled else "without fog"
        self.report(f"Exported {image.width()} x {image.height()} map {fog} to {path}")
        return True
