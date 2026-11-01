from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from battlemap_manager.main_window import TUTORIAL_DONE, MainWindow
from battlemap_manager.settings import MemoryStore, QtStore, Settings


@pytest.fixture
def dialogs(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shown: list[str] = []
    monkeypatch.setattr(window, "inform", lambda title, text: shown.append(title))
    return shown


def populate(window: MainWindow) -> None:
    window.settings.set("screen", "window")
    window.settings.set(TUTORIAL_DONE, "1")
    window.grid_panel.width_spin.setValue(4)
    window.grid_panel.opacity_spin.setValue(80)
    assert window.controller.prepare("tavern.png")
    window.session.zoom(2)
    window.session.save()


def test_reset_clears_everything_and_closes(
    window: MainWindow, app: QApplication, dialogs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    populate(window)
    assert window.controller.show()
    store = window.settings.store
    assert isinstance(store, MemoryStore)
    assert any(key.startswith("views/") for key in store.values)
    asked: list[str] = []

    def confirm(title: str, text: str) -> bool:
        asked.append(text)
        return True

    monkeypatch.setattr(window, "confirm", confirm)
    window.reset_action.trigger()
    app.processEvents()
    assert "maps folder" in asked[0] and "tutorial" in asked[0]
    assert store.values == {}, "geometry/view/tutorial flag must not be re-saved on close"
    assert dialogs == ["Settings reset"]
    assert not window.isVisible() and window.controller.window is None
    assert window.session.path is None
    # A fresh start uses defaults and runs the tour again.
    fresh = MainWindow(store)
    assert fresh.settings.grid_width() == 1.0 and fresh.settings.folder() is None
    assert fresh.settings.grid_color() == "#80ffffff"
    assert fresh.start_tutorial_if_new()
    fresh.close()


def test_reset_cancelled_keeps_settings(
    window: MainWindow, app: QApplication, dialogs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    populate(window)
    store = window.settings.store
    assert isinstance(store, MemoryStore)
    before = dict(store.values)
    monkeypatch.setattr(window, "confirm", lambda title, text: False)
    assert not window.reset_settings()
    assert store.values == before and window.isVisible() and not dialogs
    assert window.session.path == "tavern.png"


def test_reset_during_tutorial_does_not_mark_it_done(
    window: MainWindow, app: QApplication, dialogs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    window.start_tutorial()
    monkeypatch.setattr(window, "confirm", lambda title, text: True)
    assert window.reset_settings()
    app.processEvents()
    assert window.settings.store.get(TUTORIAL_DONE) is None
    assert window.tutorial is None


def test_reset_failure_keeps_window_open(
    window: MainWindow, app: QApplication, dialogs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise OSError("registry locked")

    monkeypatch.setattr(window.settings.store, "clear", fail)
    monkeypatch.setattr(window, "confirm", lambda title, text: True)
    assert not window.reset_settings()
    assert window.isVisible() and "registry locked" in window.log.toPlainText()
    assert window.settings.set("screen", "auto"), "settings stay writable after a failed reset"


def test_qt_store_clear(tmp_path: object, app: QApplication) -> None:
    path = str(tmp_path) + "/prefs.ini"
    settings = Settings(QtStore(QSettings(path, QSettings.Format.IniFormat)), pytest.fail)
    assert settings.set("grid_width", 3.0) and settings.set("views/abc", "{}")
    assert settings.reset()
    reopened = QSettings(path, QSettings.Format.IniFormat)
    assert reopened.allKeys() == []
    assert not settings.set("grid_width", 2.0)
    assert QSettings(path, QSettings.Format.IniFormat).allKeys() == []
