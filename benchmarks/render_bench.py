"""Developer-machine synchronous raster measurements, not physical input latency."""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import platform
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt, qVersion
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import DisplayGeometry
from battlemap_manager.overlays import Audience, Overlay, RenderContext, Space
from battlemap_manager.session import MapSession
from battlemap_manager.settings import MemoryStore
from battlemap_manager.shapes import MAX_SHAPES
from battlemap_manager.tools import PAN
from battlemap_manager.view import context_for

# A busy combat: a few templates per player and a few more for the monsters.
TYPICAL_SHAPES = 20
UHD = (3840, 2160)


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("faults", ctypes.c_ulong),
        ("peak", ctypes.c_size_t),
        ("working", ctypes.c_size_t),
        ("paged_peak", ctypes.c_size_t),
        ("paged", ctypes.c_size_t),
        ("nonpaged_peak", ctypes.c_size_t),
        ("nonpaged", ctypes.c_size_t),
        ("pagefile", ctypes.c_size_t),
        ("pagefile_peak", ctypes.c_size_t),
    ]


def memory_mib() -> float:
    info = MemoryCounters()
    info.cb = ctypes.sizeof(info)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(MemoryCounters),
        ctypes.c_ulong,
    ]
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(info), info.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return float(info.working) / (1024 * 1024)


@dataclass(frozen=True)
class Sample:
    index: int

    def bounds(self) -> QRectF:
        return QRectF((self.index % 10) * 250, (self.index // 10) * 200, 220, 160)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        rect = self.bounds()
        painter.setPen(Qt.GlobalColor.cyan)
        painter.drawEllipse(rect)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"Element {self.index}")


def place_shapes(scene: MapSession, total: int) -> int:
    """Place overlapping circles and squares through the real shape editor, spread over the view."""
    context = context_for(scene, scene.viewport, Audience.PLAYERS)
    area = context.image_rect().intersected(
        QRectF(0, 0, scene.viewport.width, scene.viewport.height)
    )
    columns = min(10, total)
    rows = math.ceil(total / columns)
    for i in range(total):
        first = context.from_target(
            Space.GRID,
            QPointF(
                area.left() + area.width() * (1 + i % columns) / (columns + 1),
                area.top() + area.height() * (1 + i // columns) / (rows + 1),
            ),
        )
        circle = i % 2 == 0
        scene.set_tool("circle" if circle else "rectangle")
        offset = (1.5, 0.0) if circle else (3.0, 2.0)
        second = QPointF(first.x() + offset[0], first.y() + offset[1])
        for point in (first, second):
            scene.shapes.press(point, tolerance=0.1)
            scene.shapes.release(point)
    scene.shapes.select(None)
    scene.set_tool(PAN)
    return scene.shapes.count


def measure(
    window: MainWindow,
    app: QApplication,
    extent: int,
    count: int,
    with_overlays: bool = False,
    soft_fog: bool = False,
    shapes: int = 0,
    output: tuple[int, int] = (1920, 1080),
    quarter_turns: int = 0,
    dm_preview_upright: bool = True,
    image_height: int | None = None,
) -> dict[str, object]:
    scene = window.session
    geometry = DisplayGeometry(output[0], 90)
    window.controller.close_map()
    height = extent if image_height is None else image_height
    pixmap = QPixmap(extent, height)
    pixmap.fill(Qt.GlobalColor.darkRed)
    scene.calibrate(geometry)
    scene.set_dm_preview_upright(dm_preview_upright)
    scene.prepare(f"synthetic-{extent}.png", pixmap, "")
    del pixmap
    window.settings.set("screen", "window")
    assert window.controller.show()
    player = window.controller.window
    assert player is not None
    player.resize(*output)
    app.processEvents()
    actual_output = (player.canvas.width(), player.canvas.height())
    if actual_output != output:
        raise RuntimeError(
            f"Requested output {output}, but Qt created {actual_output}. "
            "Use QT_QPA_PLATFORM=offscreen for outputs larger than the desktop."
        )
    scene.calibrate(geometry)
    scene.rotate(quarter_turns)
    assert scene.view is not None and scene.view.quarter_turns == quarter_turns
    scene.set_fog(True)
    scene.set_brush_hardness(50 if soft_fog else 100)
    if with_overlays:
        for i in range(100):
            scene.add_overlay(Overlay(f"sample-{i}", Sample(i)))
    placed = place_shapes(scene, shapes) if shapes else 0
    assert placed == shapes, f"Placed {placed} of {shapes} shapes."
    samples: list[float] = []
    for i in range(count + 10):
        start = time.perf_counter()
        scene.zoom(1 if i % 2 == 0 else -1)
        scene.pan(5 if i % 2 == 0 else -5, 0)
        scene.paint_fog(
            (extent / 4, height / 2), (extent * 3 / 4, height / 2), 120, reveal=i % 2 == 0
        )
        player.canvas.grab()
        window.preview.grab()
        elapsed = (time.perf_counter() - start) * 1000
        if i >= 10:
            samples.append(elapsed)
    result: dict[str, object] = {
        "image": [extent, height],
        "output": [player.canvas.width(), player.canvas.height()],
        "preview": [window.preview.width(), window.preview.height()],
        "overlays": 100 if with_overlays else 0,
        "shapes": placed,
        "quarter_turns": quarter_turns,
        "dm_preview_upright": dm_preview_upright,
        "brush_hardness": scene.brush_hardness,
        "cycles": count,
        "warmup": 10,
        "median_ms": statistics.median(samples),
        "p95_ms": sorted(samples)[math.ceil(count * 0.95) - 1],
        "fog_mask_mib": extent * height * 4 / (1024 * 1024),
        "process_working_mib": memory_mib(),
    }
    window.controller.close_map()
    app.processEvents()
    result["working_mib_after_close"] = memory_mib()
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cycles", type=int, default=100)
    args = parser.parse_args()
    if args.cycles < 100:
        parser.error("At least 100 measured cycles are required.")
    app = QApplication([])
    window = MainWindow(MemoryStore(), restore=False)
    window.show()
    app.processEvents()
    try:
        rows = [measure(window, app, extent, args.cycles) for extent in (2048, 4096)]
        overlays = measure(window, app, 4096, args.cycles, with_overlays=True)
        soft = measure(window, app, 4096, args.cycles, soft_fog=True)
        stress = measure(window, app, 6144, args.cycles)
        typical = measure(window, app, 4096, args.cycles, shapes=TYPICAL_SHAPES)
        capped = measure(window, app, 4096, args.cycles, shapes=MAX_SHAPES)
        uhd_base = measure(window, app, 4096, args.cycles, output=UHD)
        uhd_capped = measure(window, app, 4096, args.cycles, shapes=MAX_SHAPES, output=UHD)
        rotations = [
            measure(
                window,
                app,
                4096,
                args.cycles,
                shapes=total,
                quarter_turns=turns,
                dm_preview_upright=upright,
                image_height=3072,
            )
            for upright in (True, False)
            for turns in range(4)
            for total in (TYPICAL_SHAPES, MAX_SHAPES)
        ]
        result = {
            "environment": {
                "python": platform.python_version(),
                "qt": qVersion(),
                "os": platform.platform(),
                "cpu": platform.processor(),
                "platform": os.environ["QT_QPA_PLATFORM"],
            },
            "kind": "synchronous developer-machine paint + mutations; not visible input latency",
            "base": rows,
            "mixed_overlays": overlays,
            "soft_fog": soft,
            "stress": stress,
            "shapes_typical": typical,
            "shapes_cap": capped,
            "uhd_base": uhd_base,
            "uhd_shapes_cap": uhd_capped,
            "rotations": rotations,
            "base_target_passed": all(float(str(row["p95_ms"])) <= 33.3 for row in rows),
            "shapes_target_passed": all(
                float(str(row["p95_ms"])) <= 33.3 for row in (typical, capped)
            ),
            "rotation_target_passed": all(float(str(row["p95_ms"])) <= 33.3 for row in rotations),
            "hardware_acceptance": "pending actual laptop and TV",
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
