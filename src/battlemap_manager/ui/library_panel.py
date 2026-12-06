"""Maps folder browser: choose a folder, filter, select and prepare a map."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..controller import Controller
from ..model import filter_maps

ROLE = Qt.ItemDataRole.UserRole


class LibraryPanel(QGroupBox):
    def __init__(self, controller: Controller, report: Callable[[str], None]) -> None:
        super().__init__("Maps folder")
        self.controller, self.report = controller, report
        self._paths: tuple[str, ...] = ()
        self.folder_label = QLabel("Choose a local folder containing PNG, WebP or JPEG maps.")
        self.folder_label.setWordWrap(True)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter maps...")
        self.filter_edit.setClearButtonEnabled(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(150)
        self.choose_button = QPushButton("Choose folder")
        self.refresh_button = QPushButton("Refresh")
        self.open_button = QPushButton("Open folder")
        self.choose_button.clicked.connect(self.choose_folder)
        self.refresh_button.clicked.connect(self.refresh)
        self.open_button.clicked.connect(self.open_folder)
        buttons = QHBoxLayout()
        for button in (self.choose_button, self.refresh_button, self.open_button):
            buttons.addWidget(button)
        self.prepare_button = QPushButton("Prepare privately")
        self.prepare_button.clicked.connect(self.prepare_selected)
        layout = QVBoxLayout(self)
        layout.addWidget(self.folder_label)
        layout.addWidget(self.filter_edit)
        layout.addWidget(self.tree)
        layout.addLayout(buttons)
        layout.addWidget(self.prepare_button)
        self.filter_edit.textChanged.connect(self.fill_tree)
        self.tree.itemActivated.connect(lambda *_: self.prepare_selected())
        controller.library_changed.connect(self.refresh)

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
                self.report(
                    "No PNG, WebP or JPEG maps found. Add files in this folder and Refresh."
                )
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

    def selected_map(self) -> str | None:
        item = self.tree.currentItem()
        value: object = None if item is None else item.data(0, ROLE)
        return value if isinstance(value, str) else None

    def prepare_selected(self) -> None:
        path = self.selected_map()
        if path is not None:
            self.controller.prepare(path)
        else:
            self.report("Select an image, not a folder, to prepare.")
