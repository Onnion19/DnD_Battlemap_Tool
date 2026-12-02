"""Independent preferences; calibrated map spacing is stored in centimetres."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtGui import QColor

from .model import DisplayGeometry, MapView

DEFAULT_GRID_COLOR = "#80ffffff"
DEFAULT_GRID_WIDTH = 1.0
MIN_GRID_WIDTH = 1.0
MAX_GRID_WIDTH = 10.0


class Store(Protocol):
    def get(self, key: str) -> object: ...
    def set(self, key: str, value: object) -> None: ...
    def clear(self) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key: str) -> object:
        return self.values.get(key)

    def set(self, key: str, value: object) -> None:
        self.values[key] = value

    def clear(self) -> None:
        self.values.clear()


class QtStore:
    def __init__(self, settings: QSettings | None = None) -> None:
        self.settings = settings or QSettings("BattlemapManager", "BattlemapManager")

    def get(self, key: str) -> object:
        value: object = self.settings.value(key)
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Local preferences could not be read.")
        return value

    def set(self, key: str, value: object) -> None:
        self.settings.setValue(key, value)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Local preferences could not be saved.")

    def clear(self) -> None:
        self.settings.clear()
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Local preferences could not be cleared.")


class Settings:
    def __init__(self, store: Store, report: Callable[[str], None]) -> None:
        self.store = store
        self.report = report
        self._warned: set[str] = set()
        self._locked = False

    def _warn(self, key: str, message: str) -> None:
        if key not in self._warned:
            self._warned.add(key)
            self.report(f"{key}: {message}")

    def get(self, key: str) -> object:
        try:
            return self.store.get(key)
        except OSError as exc:
            self._warn(key, str(exc))
            return None

    def set(self, key: str, value: object) -> bool:
        if self._locked:
            return False
        try:
            self.store.set(key, value)
        except OSError as exc:
            self.report(f"{key}: {exc}")
            return False
        return True

    def reset(self) -> bool:
        """Deletes every stored preference, including per-map views and the tutorial flag.

        Later writes are ignored so closing widgets cannot re-save stale values; the
        application is expected to exit afterwards.
        """
        try:
            self.store.clear()
        except OSError as exc:
            self.report(f"Settings reset failed: {exc}")
            return False
        self._warned.clear()
        self._locked = True
        return True

    def text(self, key: str, default: str = "") -> str:
        value = self.get(key)
        if value is None:
            return default
        if isinstance(value, str):
            return value
        self._warn(key, "Invalid preference; using default.")
        return default

    def width_cm(self) -> float:
        value = self.get("picture_width_cm")
        if value is None:
            return 90.0
        try:
            if not isinstance(value, (int, float, str)):
                raise ValueError
            width = float(value)
            DisplayGeometry(1920, width)
            return width
        except ValueError:
            self._warn("picture_width_cm", "Invalid width; using 90 cm.")
            return 90.0

    def grid_color(self) -> str:
        value = self.text("grid_color", DEFAULT_GRID_COLOR)
        if len(value) == 9 and value.startswith("#") and QColor(value).isValid():
            return value
        self._warn("grid_color", "Invalid color; using white at 50% opacity.")
        return DEFAULT_GRID_COLOR

    def grid_width(self) -> float:
        """Grid line width in logical pixels on the player display."""
        value = self.get("grid_width")
        if value is None:
            return DEFAULT_GRID_WIDTH
        try:
            if not isinstance(value, (int, float, str)):
                raise ValueError
            width = float(value)
            if not MIN_GRID_WIDTH <= width <= MAX_GRID_WIDTH:
                raise ValueError
            return width
        except ValueError:
            self._warn("grid_width", "Invalid grid line width; using 1 px.")
            return DEFAULT_GRID_WIDTH

    @staticmethod
    def _view_key(folder: str, path: str) -> str:
        digest = hashlib.sha256(f"{folder}\0{path}".encode()).hexdigest()
        return f"views/{digest}"

    def view(self, folder: str, path: str, geometry: DisplayGeometry) -> MapView | None:
        key = self._view_key(folder, path)
        raw = self.get(key)
        if raw is None:
            return None
        try:
            if not isinstance(raw, str):
                raise ValueError
            data: object = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError
            numbers = []
            for field in ("zoom", "cell_cm", "center_x", "center_y"):
                number = data.get(field)
                if isinstance(number, bool) or not isinstance(number, (int, float)):
                    raise ValueError
                if not math.isfinite(number):
                    raise ValueError
                numbers.append(float(number))
            zoom, cm, x, y = numbers
            grid = data.get("grid")
            if zoom <= 0 or cm <= 0 or not isinstance(grid, bool):
                raise ValueError
            offsets = []
            for field in ("grid_offset_x", "grid_offset_y"):
                offset = data.get(field, 0.0)
                if isinstance(offset, bool) or not isinstance(offset, (int, float)):
                    raise ValueError
                if not math.isfinite(offset) or not 0 <= offset <= 1:
                    raise ValueError
                offsets.append(float(offset))
            return MapView(zoom, cm * geometry.px_per_cm, x, y, grid, offsets[0], offsets[1])
        except (ValueError, TypeError):
            self._warn(key, "Invalid saved map view; fitting the map.")
            return None

    def save_view(self, folder: str, path: str, view: MapView, geometry: DisplayGeometry) -> bool:
        return self.set(
            self._view_key(folder, path),
            json.dumps(
                {
                    "zoom": view.zoom,
                    "cell_cm": view.cell_px / geometry.px_per_cm,
                    "center_x": view.center_x,
                    "center_y": view.center_y,
                    "grid": view.grid,
                    "grid_offset_x": view.grid_offset_x,
                    "grid_offset_y": view.grid_offset_y,
                },
                allow_nan=False,
            ),
        )

    def window_geometry(self) -> QByteArray | None:
        raw = self.get("window_geometry")
        if raw is None or isinstance(raw, QByteArray):
            return raw
        self._warn("window_geometry", "Invalid window geometry; using default.")
        return None

    def folder(self) -> Path | None:
        path = self.text("library")
        return Path(path) if path else None

    def collapsed_panels(self) -> frozenset[str]:
        """Names of the control panels the user collapsed."""
        return frozenset(name for name in self.text("collapsed_panels").split(",") if name)

    def dm_preview_upright(self) -> bool:
        value = self.text("dm_preview_upright", "1")
        if value not in ("0", "1"):
            self._warn("dm_preview_upright", "Invalid preview mode; keeping the DM map upright.")
            return True
        return value == "1"

    def set_collapsed_panels(self, names: frozenset[str]) -> bool:
        return self.set("collapsed_panels", ",".join(sorted(names)))
