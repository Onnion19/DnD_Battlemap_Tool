"""Build and verify a relocated Windows portable; no installer or bundled Git."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from battlemap_manager import __version__

ROOT = Path(__file__).resolve().parents[1]
NAME = "BattlemapManager"
SOURCE_ARCHIVES = (
    (
        "https://download.qt.io/official_releases/qt/6.10/6.10.2/submodules/"
        "qtbase-everywhere-src-6.10.2.tar.xz",
        "aeb78d29291a2b5fd53cb55950f8f5065b4978c25fb1d77f627d695ab9adf21e",
    ),
    (
        "https://download.qt.io/official_releases/qt/6.10/6.10.2/submodules/"
        "qtimageformats-everywhere-src-6.10.2.tar.xz",
        "8b8f9c718638081e7b3c000e7f31910140b1202a98e98df5d1b496fe6f639d67",
    ),
    (
        "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.2-src/"
        "pyside-setup-everywhere-src-6.10.2.tar.xz",
        "05eec38bb71bffff8860786e3c0766cc4b86affc72439bd246c54889bdcb7400",
    ),
)


def include_sources(distribution: Path) -> None:
    cache = ROOT / "build" / "sources"
    cache.mkdir(parents=True, exist_ok=True)
    destination = distribution / "THIRD-PARTY-SOURCES"
    destination.mkdir(exist_ok=True)
    for url, expected in SOURCE_ARCHIVES:
        archive = cache / url.rsplit("/", 1)[-1]
        if not archive.exists():
            with urllib.request.urlopen(url, timeout=120) as response, archive.open("wb") as output:
                shutil.copyfileobj(response, output)
        with archive.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise RuntimeError(f"Official source checksum mismatch: {archive}")
        shutil.copy2(archive, destination)
        with tarfile.open(archive) as source_bundle:
            for member in source_bundle:
                parts = Path(member.name).parts
                name = Path(member.name).name.lower()
                if member.isfile() and (
                    "LICENSES" in parts
                    or "license" in name
                    or "copying" in name
                    or name in {"copyright", "copyright.txt"}
                ):
                    if ".." in parts or Path(member.name).is_absolute():
                        raise RuntimeError("Unsafe source archive member.")
                    target = distribution / "THIRD-PARTY-NOTICES" / archive.stem / member.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    stream = source_bundle.extractfile(member)
                    if stream is None:
                        raise RuntimeError("Source license could not be extracted.")
                    with stream, target.open("wb") as output:
                        shutil.copyfileobj(stream, output)
    shutil.copy2(
        ROOT / "packaging" / "qt-notice.txt", distribution / "THIRD-PARTY-NOTICES" / "QT-NOTICE.txt"
    )
    (destination / "SHA256SUMS.txt").write_text(
        "".join(f"{digest}  {url.rsplit('/', 1)[-1]}\n" for url, digest in SOURCE_ARCHIVES),
        encoding="ascii",
    )


def verify(executable: Path, output: Path) -> None:
    environment = dict(os.environ)
    environment["PATH"] = str(Path(os.environ["SYSTEMROOT"]) / "System32")
    for variable in ("PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        environment.pop(variable, None)
    environment["QT_QPA_PLATFORM"] = "offscreen"
    subprocess.run(
        [str(executable), "--smoke", "--smoke-output", str(output)],
        cwd=executable.parent,
        env=environment,
        check=True,
        timeout=90,
    )
    if json.loads(output.read_text(encoding="utf-8")).get("ok") is not True:
        raise RuntimeError("Portable smoke did not report success.")


def main() -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onedir",
            "--windowed",
            "--name",
            NAME,
            "--paths",
            str(ROOT / "src"),
            "--distpath",
            str(ROOT / "dist"),
            "--workpath",
            str(ROOT / "build"),
            "--specpath",
            str(ROOT / "build"),
            "--additional-hooks-dir",
            str(ROOT / "packaging" / "hooks"),
            str(ROOT / "packaging" / "entry.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    distribution = ROOT / "dist" / NAME
    covered_modules = {
        "Qt6Core.dll",
        "Qt6Gui.dll",
        "Qt6Network.dll",
        "Qt6Widgets.dll",
        "Qt6OpenGL.dll",
    }
    unexpected = {file.name for file in distribution.rglob("Qt6*.dll")} - covered_modules
    if unexpected:
        raise RuntimeError(
            f"Qt modules lack approved license/source coverage: {sorted(unexpected)}"
        )
    shutil.copy2(ROOT / "README.md", distribution)
    notices = distribution / "THIRD-PARTY-NOTICES"
    notices.mkdir(exist_ok=True)
    for name in ("PySide6", "PySide6_Essentials", "shiboken6", "pyinstaller", "numpy"):
        package = importlib.metadata.distribution(name)
        for package_file in package.files or ():
            if "license" in str(package_file).lower() or "copying" in str(package_file).lower():
                source = Path(str(package.locate_file(package_file)))
                if source.is_file():
                    destination = notices / name / Path(str(package_file))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python-LICENSE.txt")
    include_sources(distribution)
    verify(distribution / f"{NAME}.exe", ROOT / "dist" / "packaged-smoke.json")
    archive = ROOT / "dist" / f"{NAME}-{__version__}-win64-portable.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for file in sorted(distribution.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(distribution.parent))
    with tempfile.TemporaryDirectory(prefix="battlemap relocation with spaces ") as directory:
        relocated = Path(directory)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(relocated)
        verify(relocated / NAME / f"{NAME}.exe", ROOT / "dist" / "relocated-smoke.json")
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(f"Verified portable: {archive}\nSHA256: {digest}")


if __name__ == "__main__":
    main()
