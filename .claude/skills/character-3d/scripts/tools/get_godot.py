"""Fetches the Godot 4.6.3 program from the public Docker image barichello/godot-ci and checks its fingerprint.

usage: python get_godot.py [/opt/c3d/godot]
Andreas has said yes to this version for every thread; ask him before another one (see SKILL.md, "Set up").
Used where godotengine.org and Godot's GitHub releases cannot be reached.
"""

import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.request

IMAGE, TAG = "barichello/godot-ci", "4.6.3"
LAYER = "sha256:7161451b2dbcf9c7f398945b73efbb2eb65a3f91a206dc064287b4f6566a8f96"  # holds usr/local/bin/godot
GODOT = "f64d4ed19fc9df9440321653fcc80df8c6e365ba7b6de0a29e2cfa9fa71bfeb3"  # sha256 of the program itself


def main(out="/opt/c3d/godot"):
    ask = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{IMAGE}:pull"
    token = json.load(urllib.request.urlopen(ask))["token"]
    r = urllib.request.Request(f"https://registry-1.docker.io/v2/{IMAGE}/blobs/{LAYER}", headers={"Authorization": f"Bearer {token}"})
    part = out + ".part"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with urllib.request.urlopen(r) as web, tarfile.open(fileobj=web, mode="r|gz") as tar:
        for m in tar:  # the layer is large; stop as soon as the program has gone by
            if m.name.lstrip("./") == "usr/local/bin/godot":
                with open(part, "wb") as f:
                    shutil.copyfileobj(tar.extractfile(m), f)
                break
        else:
            sys.exit(f"no Godot in {IMAGE}:{TAG}")
    got = hashlib.file_digest(open(part, "rb"), "sha256").hexdigest()
    if got != GODOT:
        os.remove(part)
        sys.exit(f"wrong fingerprint {got}: not installed")
    os.chmod(part, 0o755)
    os.replace(part, out)
    print("Godot 4.6.3 is at", out)


if __name__ == "__main__":
    main(*sys.argv[1:2])
