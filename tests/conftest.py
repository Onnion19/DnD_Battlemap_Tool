from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from battlemap_manager.main_window import MainWindow
from battlemap_manager.session import MapSession
from battlemap_manager.settings import MemoryStore, Settings
from battlemap_manager.shapes import SHAPE_TYPES, GenericShape


@pytest.fixture(scope="session")
def app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        return QApplication([])
    assert isinstance(instance, QApplication)
    return instance


@pytest.fixture
def maps(tmp_path: Path, app: QApplication) -> Path:
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("#c03030"))
    for name in ("tavern.png", "dungeons/crypt.webp"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        assert image.save(str(path))
    return tmp_path


@pytest.fixture
def window(app: QApplication, maps: Path) -> Iterator[MainWindow]:
    window = MainWindow(MemoryStore(), restore=False)
    assert window.controller.set_library(maps)
    window.show()
    app.processEvents()
    yield window
    window.close()
    app.processEvents()


@pytest.fixture
def session(app: QApplication) -> Iterator[MapSession]:
    scene = MapSession(Settings(MemoryStore(), lambda message: pytest.fail(message)))
    yield scene
    scene.clear()


@pytest.fixture
def shape_registry() -> Iterator[dict[str, type[GenericShape]]]:
    """The live shape registry, restored afterwards so tests can register toy kinds."""
    saved = dict(SHAPE_TYPES)
    yield SHAPE_TYPES
    SHAPE_TYPES.clear()
    SHAPE_TYPES.update(saved)
