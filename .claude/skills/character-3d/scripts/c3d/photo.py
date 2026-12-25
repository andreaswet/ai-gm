"""Pictures of the finished model, taken inside Godot with the shading the game uses."""

import json
import math
import os
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.join(HERE, "..", "..", "godot")
GODOT = os.environ.get("GODOT", "/opt/c3d/godot")


def style_file(name):
    return os.path.join(HERE, "..", "..", "config", "styles", name + ".json")


def shoot(scenes, timeout=600):
    """Run a list of scenes (see godot/shoot.gd for the fields)."""
    for out in {c["out"] for s in scenes for c in s["cameras"]}:  # so that an old picture can't pass for a new one
        if os.path.exists(out):
            os.remove(out)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"scenes": scenes}, f)
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 320x240x24", GODOT, "--path", STUDIO]
    cmd += ["--rendering-driver", "opengl3", "--audio-driver", "Dummy", "--script", "shoot.gd", "--", f.name]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    os.unlink(f.name)
    bad = [x for x in (r.stdout + r.stderr).splitlines() if "ERROR" in x or "error" in x.lower()]
    missing = [c["out"] for s in scenes for c in s["cameras"] if not os.path.exists(c["out"])]
    if missing or r.returncode:
        raise RuntimeError("Godot took no picture:\n" + "\n".join(bad[:12] or [r.stdout[-1500:], r.stderr[-1500:]]))
    return bad


def around(yaw, target, distance=6.0, up=5.0):
    """Camera position: yaw 0 is in front, 90 looks at the character's left side."""
    a, e = math.radians(yaw), math.radians(up)
    x, y, z = target
    return [x + distance * math.sin(a) * math.cos(e), y + distance * math.sin(e), z + distance * math.cos(a) * math.cos(e)]


def camera(out, yaw=0, look=(0, 1, 0), span=2.0, size=(600, 900), up=5.0, distance=8.0, **k):
    """A camera with no perspective, for comparing with flat pictures. span: metres from top to bottom."""
    return dict(out=out, pos=around(yaw, look, distance, up), look=list(look), ortho=span, size=list(size), **k)


def fight_camera(out, look=(0, 0.9, 0), distance=27.0, tilt=52.0, fov=20.0, yaw=35.0, size=(1280, 720), **k):
    """The game's fight camera (docs/decisions/D-236 and the fight test)."""
    return dict(out=out, pos=around(yaw, look, distance, tilt), look=list(look), fov=fov, size=list(size), **k)


def sheet(rows, out, gap=6, back=(38, 40, 44), labels=None, width=None):
    """Paste pictures in rows. Each row is a list of paths or images."""
    ims = [[Image.open(p).convert("RGB") if isinstance(p, str) else p.convert("RGB") for p in r] for r in rows]
    full = max(sum(i.width for i in r) + gap * (len(r) - 1) for r in ims)
    fit = []
    for r in ims:
        w = sum(i.width for i in r)
        k = (full - gap * (len(r) - 1)) / w
        fit.append([i.resize((round(i.width * k), round(i.height * k)), Image.LANCZOS) for i in r] if abs(k - 1) > 0.01 else r)
    page = Image.new("RGB", (full, sum(max(i.height for i in r) for r in fit) + gap * (len(fit) - 1)), back)
    y = 0
    for n, r in enumerate(fit):
        x = 0
        for m, i in enumerate(r):
            page.paste(i, (x, y))
            if labels and labels[n][m]:
                d = ImageDraw.Draw(page)
                font = ImageFont.load_default(size=max(16, full // 60))
                d.text((x + 12, y + 10), labels[n][m], fill=(20, 22, 26), font=font, stroke_width=2, stroke_fill=(225, 230, 235))
            x += i.width + gap
        y += max(i.height for i in r) + gap
    if width:
        page = page.resize((width, round(page.height * width / page.width)), Image.LANCZOS)
    page.save(out, quality=90)
    return page.size
