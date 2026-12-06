from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from battlemap_manager.library import FolderLibrary, path_problem
from battlemap_manager.model import DisplayGeometry, MapView
from battlemap_manager.settings import MemoryStore, QtStore, Settings


def test_library_nested_readonly_refresh(maps: Path) -> None:
    library = FolderLibrary(maps)
    original = library.file_path("tavern.png").read_bytes()
    assert library.list_maps() == ("dungeons/crypt.webp", "tavern.png")
    (maps / "new.PNG").write_bytes(original)
    assert "new.PNG" in library.list_maps()
    assert library.file_path("tavern.png").read_bytes() == original
    with pytest.raises(FileNotFoundError):
        library.file_path("gone.png")


@pytest.mark.parametrize(
    "ref",
    [
        "../outside.png",
        "/a.png",
        "C:/a.png",
        "a\\b.png",
        "a//b.png",
        "a/./b.png",
        "a.gif",
        "../outside.jpg",
        "a//b.jpeg",
        "",
        "a.png ",
        "a\x00.png",
    ],
)
def test_invalid_paths(maps: Path, ref: str) -> None:
    assert path_problem(ref) is not None
    with pytest.raises(ValueError):
        FolderLibrary(maps).file_path(ref)


def test_junction_not_followed(maps: Path, tmp_path: Path) -> None:
    target = tmp_path / "real"
    target.mkdir()
    (target / "inside.png").write_bytes((maps / "tavern.png").read_bytes())
    link = maps / "linked"
    os.system(f'cmd /c mklink /J "{link}" "{target}" >nul')
    assert link.is_junction()
    try:
        library = FolderLibrary(maps)
        assert "linked/inside.png" not in library.list_maps()
        with pytest.raises(OSError, match="junction"):
            library.file_path("linked/inside.png")
    finally:
        link.rmdir()


def test_bad_library_and_walk_error(maps: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(OSError):
        FolderLibrary(maps / "missing")
    library = FolderLibrary(maps)

    def fail(*args: object, **kwargs: object) -> object:
        raise PermissionError("cannot read")

    monkeypatch.setattr(os, "walk", fail)
    with pytest.raises(PermissionError):
        library.list_maps()


def test_settings_invalid_warn_once_and_write_failure() -> None:
    messages: list[str] = []
    store = MemoryStore()
    settings = Settings(store, messages.append)
    store.set("picture_width_cm", "huge")
    assert settings.width_cm() == 90
    assert settings.width_cm() == 90
    store.set("grid_color", "red")
    assert settings.grid_color() == "#80ffffff"
    assert len(messages) == 2
    assert settings.grid_width() == 1.0
    store.set("grid_width", "2.5")  # QSettings returns strings
    assert settings.grid_width() == 2.5
    for invalid in ("thick", 0.5, 11, [3]):
        store.set("grid_width", invalid)
        assert settings.grid_width() == 1.0
    assert len(messages) == 3

    class BadStore:
        def get(self, key: str) -> object:
            raise OSError("read failed")

        def set(self, key: str, value: object) -> None:
            raise OSError("write failed")

        def clear(self) -> None:
            raise OSError("clear failed")

    settings = Settings(BadStore(), messages.append)
    assert settings.text("screen", "auto") == "auto"
    assert not settings.set("screen", "window")
    assert "write failed" in messages[-1]
    assert not settings.reset()
    assert "clear failed" in messages[-1]


@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 2])
def test_restore_physical_adjusted_grid(ratio: float) -> None:
    messages: list[str] = []
    store = MemoryStore()
    settings = Settings(store, messages.append)
    geometry = DisplayGeometry(1920, 90)
    original = MapView(2, 80, 1000, 900, False)
    assert settings.save_view("folder", "a.png", original, geometry)
    restored = settings.view("folder", "a.png", DisplayGeometry(1920 / ratio, 90))
    assert restored is not None
    assert restored.cell_px * ratio == pytest.approx(original.cell_px)
    assert restored.zoom == original.zoom and not restored.grid
    assert not messages


@pytest.mark.parametrize(
    "raw",
    [
        "{bad",
        "[]",
        '{"zoom": false}',
        json.dumps(
            {
                "zoom": 1,
                "cell_cm": float("nan"),
                "center_x": 0,
                "center_y": 0,
                "grid": True,
            }
        ),
    ],
)
def test_corrupt_view_reports(raw: str) -> None:
    messages: list[str] = []
    settings = Settings(MemoryStore(), messages.append)
    settings.set(settings._view_key("f", "a.png"), raw)
    assert settings.view("f", "a.png", DisplayGeometry(1920)) is None
    assert messages


def test_real_qsettings_roundtrip(tmp_path: Path) -> None:
    path = str(tmp_path / "preferences.ini")
    settings = Settings(QtStore(QSettings(path, QSettings.Format.IniFormat)), pytest.fail)
    assert settings.set("screen", "window")
    assert settings.save_view("f", "a.png", MapView(1, 50, 2, 3), DisplayGeometry(1920))
    reopened = Settings(QtStore(QSettings(path, QSettings.Format.IniFormat)), pytest.fail)
    assert reopened.text("screen") == "window"
    assert reopened.view("f", "a.png", DisplayGeometry(1920)) == MapView(1, 50, 2, 3)


def test_grid_offset_saved_and_legacy_views_default_to_zero() -> None:
    store = MemoryStore()
    settings = Settings(store, lambda _: None)
    geometry = DisplayGeometry(1920)
    view = MapView(1.5, 54.0, 10, 20, True, 0.25, 0.75)
    assert settings.save_view("f", "m.png", view, geometry)
    loaded = settings.view("f", "m.png", geometry)
    assert loaded is not None
    assert (loaded.grid_offset_x, loaded.grid_offset_y) == (0.25, 0.75)
    raw = json.loads(str(next(v for v in store.values.values() if "grid_offset_x" in str(v))))
    for field in ("grid_offset_x", "grid_offset_y"):
        raw.pop(field)
    key = next(k for k, v in store.values.items() if "grid_offset_x" in str(v))
    store.values[key] = json.dumps(raw)
    legacy = settings.view("f", "m.png", geometry)
    assert legacy is not None and (legacy.grid_offset_x, legacy.grid_offset_y) == (0, 0)
    raw["grid_offset_x"] = 2
    store.values[key] = json.dumps(raw)
    assert settings.view("f", "m.png", geometry) is None
