"""Exclude unrelated icon, input-method and image plugins and their dependencies."""

from pathlib import Path

from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
binaries = [
    (source, destination)
    for source, destination in binaries
    if "plugins" not in Path(source).parts
    or Path(source).name.lower()
    in {"qjpeg.dll", "qwebp.dll", "qwindows.dll", "qoffscreen.dll", "qminimal.dll"}
]
