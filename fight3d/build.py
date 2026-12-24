"""Builds the 3D fight view for the web app (D-259): fetches Godot, exports the project in this
folder and packs the files where the web app looks for them. See README.md.

usage: python fight3d/build.py [--out folder]

``GODOT`` may name a Godot 4.6.3 program to use instead of fetching one. What is fetched is
checked against the fingerprints below before it is used, and kept in ``AIGM_GODOT_CACHE``
(``~/.cache/aigm-godot`` when unset), so a second build fetches nothing.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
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
VERSION = "4.6.3"
RELEASE = f"https://github.com/godotengine/godot/releases/download/{VERSION}-stable"
EDITOR = f"Godot_v{VERSION}-stable_linux.x86_64"
PROGRAM_SHA256 = "f64d4ed19fc9df9440321653fcc80df8c6e365ba7b6de0a29e2cfa9fa71bfeb3"
TEMPLATE = "web_nothreads_release.zip"
"""The one export template needed. It lies in a 1.2 GB file, so only its part is fetched."""
TEMPLATE_SHA256 = "1446f79dc12f60ce5d244c39fb6628ec298337ca5c4f91a16491feea72aa1bc9"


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


def godot(cache: Path) -> Path:
    """The Godot program, fetched when there is none."""
    if named := os.environ.get("GODOT"):
        return Path(named)
    path = cache / EDITOR
    if not path.is_file():
        if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
            sys.exit(f"Set GODOT to a Godot {VERSION} program: only Linux on x86-64 fetches it.")
        with urllib.request.urlopen(f"{RELEASE}/{EDITOR}.zip") as answer:
            packed = zipfile.ZipFile(io.BytesIO(answer.read()))
        _keep(packed.read(EDITOR), PROGRAM_SHA256, path)
        path.chmod(0o755)
    return path


def template(cache: Path) -> None:
    """The web export template, where Godot looks for it below ``cache``."""
    path = cache / "godot" / "export_templates" / f"{VERSION}.stable" / TEMPLATE
    if not path.is_file():
        remote = io.BufferedReader(
            Remote(f"{RELEASE}/Godot_v{VERSION}-stable_export_templates.tpz"), 1 << 20
        )
        with zipfile.ZipFile(remote) as templates:
            _keep(templates.read(f"templates/{TEMPLATE}"), TEMPLATE_SHA256, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    out = parser.parse_args().out
    cache = Path(os.environ.get("AIGM_GODOT_CACHE") or Path.home() / ".cache" / "aigm-godot")
    program = godot(cache)
    template(cache)
    with tempfile.TemporaryDirectory() as scratch:
        # Godot writes beside the project, so it works on a copy, and finds only our template.
        project = Path(scratch) / "project"
        shutil.copytree(HERE, project, ignore=shutil.ignore_patterns(".godot", "*.py", "*.md"))
        made = Path(scratch) / "web"
        made.mkdir()
        command = [
            program,
            "--headless",
            "--path",
            project,
            "--export-release",
            "Web",
            made / "index.html",
        ]
        ran = subprocess.run(
            list(map(str, command)),
            env={**os.environ, "XDG_DATA_HOME": str(cache), "XDG_CONFIG_HOME": scratch},
            capture_output=True,
            text=True,
            timeout=600,
        )
        # Godot ends well even when a script doesn't compile, so what it says is read too. That a
        # bare machine has no fonts (fontconfig) does no harm: the view draws no text.
        said = ran.stdout + ran.stderr
        faults = [s for s in said.splitlines() if "ERROR" in s and "fontconfig" not in s]
        if ran.returncode or faults or not (made / "index.pck").is_file():
            sys.exit(
                "\n".join([f"Godot could not build the view ({ran.returncode}):", *faults, said])
            )
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        for name in ("index.js", "index.wasm", "index.pck"):
            packed = gzip.compress((made / name).read_bytes(), mtime=0)
            (out / f"{name}.gz").write_bytes(packed)
            print(f"{out / name}.gz: {len(packed) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
