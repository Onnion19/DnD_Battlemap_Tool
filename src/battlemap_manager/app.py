"""Application entry point and self-contained portable smoke verification."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer, qVersion
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from . import __version__
from .main_window import MainWindow
from .settings import MemoryStore


def smoke(app: QApplication) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="battlemap-smoke-") as directory:
        folder = Path(directory)
        image = QImage(400, 300, QImage.Format.Format_RGB32)
        image.fill(QColor("#c03030"))
        for name in ("map.png", "nested/map.webp", "nested/map.jpg", "nested/map.jpeg"):
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            if not image.save(str(path)):
                raise RuntimeError(f"Image plugin cannot write {name}.")
        original = (folder / "map.png").read_bytes()
        window = MainWindow(MemoryStore(), restore=False)
        window.show()
        app.processEvents()
        try:
            controller = window.controller
            if not controller.set_library(folder) or not controller.prepare("map.png"):
                raise RuntimeError(window.log.toPlainText())
            if controller.window is not None or window.session.shared:
                raise RuntimeError("Preparation unexpectedly published the map.")
            window.session.set_fog(True)
            window.session.set_grid(False)
            if not controller.show():
                raise RuntimeError("Fogged map could not be published.")
            app.processEvents()
            player = controller.window
            if player is None:
                raise RuntimeError("Player window was not created.")
            canvas = player.canvas
            shot = canvas.grab().toImage()
            if shot.pixelColor(shot.width() // 2, shot.height() // 2).name() != "#000000":
                raise RuntimeError("Full fog failed to conceal the map.")
            window.session.paint_fog(
                (200, 150), (200, 150), 150, reveal=True, hardness=50, target_opacity=50
            )
            shot = canvas.grab().toImage()
            red = shot.pixelColor(shot.width() // 2, shot.height() // 2).red()
            if not 90 <= red <= 100:
                raise RuntimeError("Partial-opacity fog failed to dim the map.")
            mask = window.session.fog_mask
            if mask is None or not 128 < mask.pixelColor(260, 150).alpha() < 255:
                raise RuntimeError("Soft fog brush failed to feather its edge.")
            window.session.paint_fog((200, 150), (200, 150), 150, reveal=True)
            shot = canvas.grab().toImage()
            if shot.pixelColor(shot.width() // 2, shot.height() // 2).name() == "#000000":
                raise RuntimeError("Reveal failed to expose the map.")
            mask = window.session.fog_mask
            window.session.rotate(1)
            shot = canvas.grab().toImage()
            if (
                window.session.view is None
                or window.session.view.quarter_turns != 1
                or window.session.fog_mask is not mask
                or shot.pixelColor(shot.width() // 2, shot.height() // 2).name() != "#c03030"
            ):
                raise RuntimeError("Rotation failed to carry the revealed map and fog together.")
            window.session.set_dm_preview_upright(False)
            window.preview.grab()
            if window.session.presentation_blocked:
                raise RuntimeError("Following the rotated scene failed in the DM preview.")
            window.session.zoom(1)
            window.session.save()
            controller.close_map()
            for name in ("nested/map.webp", "nested/map.jpg", "nested/map.jpeg"):
                if not controller.prepare(name):
                    raise RuntimeError(f"Portable image decoding failed: {name}.")
                if window.session.fog_enabled or window.session.shared:
                    raise RuntimeError("Replacement retained fog/publication.")
                if window.session.view is None or window.session.view.quarter_turns != 0:
                    raise RuntimeError("Replacement retained rotation.")
            if (folder / "map.png").read_bytes() != original:
                raise RuntimeError("Source image was modified.")
            if window.log.toPlainText():
                raise RuntimeError(window.log.toPlainText())
            return {
                "ok": True,
                "version": __version__,
                "python": sys.version.split()[0],
                "qt": qVersion(),
                "png": True,
                "webp": True,
                "jpeg": True,
                "private_prepare": True,
                "fog": True,
                "soft_opacity_fog": True,
                "rotation": True,
                "dm_preview_mode": True,
                "source_unchanged": True,
            }
        finally:
            window.close()
            app.processEvents()


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone battlemap presentation")
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--smoke-output", type=Path)
    args = parser.parse_args()
    if args.smoke:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    app.setOrganizationName("BattlemapManager")
    app.setApplicationName("BattlemapManager")
    app.setApplicationVersion(__version__)
    if args.smoke:
        result = smoke(app)
        text = json.dumps(result, indent=2)
        if args.smoke_output:
            args.smoke_output.write_text(text, encoding="utf-8")
        if sys.stdout is not None:
            print(text)
        return 0
    window = MainWindow()
    if args.folder is not None:
        window.controller.set_library(args.folder)
    window.show()
    # Deferred so the tour measures the laid-out window.
    QTimer.singleShot(0, window.start_tutorial_if_new)
    return app.exec()
