"""Builds the 3D fight view: for the web app (D-259), packed where the web app looks for it, or as
a Windows program (D-394). It fetches Godot and exports the project in this folder. See README.md.

usage: python fight3d/build.py [--windows] [--out folder]

``GODOT`` may name a Godot 4.6.3 program to use instead of fetching one. What is fetched is
checked against the fingerprints below before it is used, and kept in ``AIGM_GODOT_CACHE``
(``~/.cache/aigm-godot`` when unset), so a second build fetches nothing.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "src" / "aigm" / "web" / "fight3d"
FONTS = HERE.parent / "src" / "aigm" / "web" / "static" / "fonts"
VERSION = "4.6.3"
RELEASE = f"https://github.com/godotengine/godot/releases/download/{VERSION}-stable"
EDITOR = f"Godot_v{VERSION}-stable_linux.x86_64"
PROGRAM_SHA256 = "f64d4ed19fc9df9440321653fcc80df8c6e365ba7b6de0a29e2cfa9fa71bfeb3"
TEMPLATES = {
    "Web": (
        "web_nothreads_release.zip",
        "1446f79dc12f60ce5d244c39fb6628ec298337ca5c4f91a16491feea72aa1bc9",
    ),
    "Windows": (
        "windows_release_x86_64.exe",
        "91724f15024a3a545e28ccd83134403d31ce2323a38e51c95e4dfa282f732ab6",
    ),
}
"""The export template each preset needs. Only that part of a 1.2 GB file is fetched."""
PROGRAM = "ai-gm.exe"


class Remote(io.RawIOBase):
    """A file on the web, read in parts, for :class:`zipfile.ZipFile`."""

    def __init__(self, url: str) -> None:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD")) as answer:
            self.url = answer.url  # after GitHub's redirect
            self.size = int(answer.headers["Content-Length"])
        self.at = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        self.at = offset + {os.SEEK_SET: 0, os.SEEK_CUR: self.at, os.SEEK_END: self.size}[whence]
        return self.at

    def tell(self) -> int:
        return self.at

    def readinto(self, buffer: memoryview) -> int:
        end = min(self.at + len(buffer), self.size)
        if end <= self.at:
            return 0
        wanted = {"Range": f"bytes={self.at}-{end - 1}"}
        with urllib.request.urlopen(urllib.request.Request(self.url, headers=wanted)) as answer:
            data = answer.read()
        buffer[: len(data)] = data
        self.at += len(data)
        return len(data)


def _keep(data: bytes, sha256: str, path: Path) -> Path:
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        sys.exit(f"{path.name}: wrong fingerprint {got}, so it isn't used")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(data)
    part.replace(path)
    return path


def cache() -> Path:
    return Path(os.environ.get("AIGM_GODOT_CACHE") or Path.home() / ".cache" / "aigm-godot")


def found_godot() -> Path | None:
    """The Godot program, if this computer has it."""
    path = Path(os.environ.get("GODOT") or cache() / EDITOR)
    return path if path.is_file() else None


def godot() -> Path:
    """The Godot program, fetched when there is none."""
    path = found_godot() or cache() / EDITOR
    if not path.is_file():
        if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
            sys.exit(f"Set GODOT to a Godot {VERSION} program: only Linux on x86-64 fetches it.")
        with urllib.request.urlopen(f"{RELEASE}/{EDITOR}.zip") as answer:
            packed = zipfile.ZipFile(io.BytesIO(answer.read()))
        _keep(packed.read(EDITOR), PROGRAM_SHA256, path)
        path.chmod(0o755)
    return path


def template(preset: str) -> None:
    """The preset's export template, where Godot looks for it below the cache."""
    name, sha256 = TEMPLATES[preset]
    path = cache() / "godot" / "export_templates" / f"{VERSION}.stable" / name
    if not path.is_file():
        remote = io.BufferedReader(
            Remote(f"{RELEASE}/Godot_v{VERSION}-stable_export_templates.tpz"), 1 << 20
        )
        with zipfile.ZipFile(remote) as templates:
            _keep(templates.read(f"templates/{name}"), sha256, path)


def copy(project: Path, program: bool) -> Path:
    """The Godot project, copied to ``project``. The ``program`` has the page's fonts too, and a
    made-up fight to play."""
    shutil.copytree(HERE, project, ignore=shutil.ignore_patterns(".godot", "*.py", "*.md"))
    if program:
        from aigm.web.fight3d import test_scene  # only here: the web build has just this folder

        fonts = shutil.ignore_patterns("Cormorant*", "cormorant*", "SourceSerif*", "sourceserif*")
        shutil.copytree(FONTS, project / "program" / "fonts", ignore=fonts)
        (project / "demo.json").write_text(json.dumps(test_scene()), encoding="utf-8")
    return project


def export(preset: str, name: str, scratch: Path) -> Path:
    """The folder in ``scratch`` with what Godot made of the project."""
    program = godot()
    template(preset)
    # Godot writes beside the project, so it works on a copy, and finds only our template.
    project = copy(scratch / "project", program=preset == "Windows")
    made = scratch / "made"
    made.mkdir()
    command = [program, "--headless", "--path", project, "--export-release", preset, made / name]
    ran = subprocess.run(
        list(map(str, command)),
        env={**os.environ, "XDG_DATA_HOME": str(cache()), "XDG_CONFIG_HOME": str(scratch)},
        capture_output=True,
        text=True,
        timeout=600,
    )
    # Godot ends well even when a script doesn't compile, so what it says is read too. That a
    # bare machine has no fonts (fontconfig) does no harm: Godot brings its own.
    said = ran.stdout + ran.stderr
    faults = [s for s in said.splitlines() if "ERROR" in s and "fontconfig" not in s]
    if ran.returncode or faults or not (made / name).is_file():
        sys.exit("\n".join([f"Godot could not build the view ({ran.returncode}):", *faults, said]))
    return made


def web(out: Path, scratch: Path) -> None:
    made = export("Web", "index.html", scratch)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for name in ("index.js", "index.wasm", "index.pck"):
        packed = gzip.compress((made / name).read_bytes(), mtime=0)
        (out / f"{name}.gz").write_bytes(packed)
        print(f"{out / name}.gz: {len(packed) / 1e6:.1f} MB")


def windows(out: Path, scratch: Path) -> None:
    made = export("Windows", PROGRAM, scratch)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(made / PROGRAM, out / PROGRAM)
    print(f"{out / PROGRAM}: {(out / PROGRAM).stat().st_size / 1e6:.1f} MB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", action="store_true", help="a Windows program, not the web")
    parser.add_argument("--out", type=Path)
    given = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        if given.windows:
            windows(given.out or HERE.parent / "dist", Path(scratch))
        else:
            web(given.out or OUT, Path(scratch))


if __name__ == "__main__":
    main()
