"""Read-only image assets rooted in the user-selected folder."""

from __future__ import annotations

import os
from pathlib import Path


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def path_problem(ref: str) -> str | None:
    if not ref or ref != ref.strip():
        return "Map path must be nonempty and have no surrounding spaces."
    if "\\" in ref or ref.startswith("/") or any(p in ("", ".", "..") for p in ref.split("/")):
        return "Map path must be relative to the library with safe folder components."
    if any(c in ref for c in '<>:"|?*') or any(ord(c) < 32 for c in ref):
        return "Map path contains invalid filename characters."
    if not ref.lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
        return "Only PNG, WebP and JPEG images are supported."
    return None


class FolderLibrary:
    def __init__(self, folder: Path) -> None:
        self.folder = folder.absolute()
        self._check_root()

    @property
    def key(self) -> str:
        return os.path.normcase(str(self.folder))

    def _check_root(self) -> None:
        if is_link(self.folder) or not self.folder.is_dir():
            raise OSError(f"Library is missing, not a directory, or a link: {self.folder}")

    def list_maps(self) -> tuple[str, ...]:
        self._check_root()
        found: list[str] = []

        def failed(error: OSError) -> None:
            raise error

        for directory, names, files in os.walk(self.folder, onerror=failed):
            names[:] = [name for name in names if not is_link(Path(directory, name))]
            for name in files:
                path = Path(directory, name)
                ref = path.relative_to(self.folder).as_posix()
                if path_problem(ref) is None and not is_link(path):
                    found.append(ref)
        return tuple(sorted(found, key=lambda s: (s.casefold(), s)))

    def file_path(self, ref: str) -> Path:
        problem = path_problem(ref)
        if problem:
            raise ValueError(problem)
        self._check_root()
        current = self.folder
        for part in ref.split("/"):
            current /= part
            if is_link(current):
                raise OSError(f"Links and junctions are not allowed: {current}")
        if not current.is_file():
            raise FileNotFoundError(f"Map is missing from the library: {ref}")
        return current
