#!/usr/bin/env bash
# Installs what the skill needs into /opt/c3d (about 1.5 GB, a few minutes). Safe to run again.
# It does not fetch Godot: see SKILL.md, "Set up", for why that needs a yes first.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
home="${C3D_HOME:-/opt/c3d}"
mkdir -p "$home"
[ -x "$home/venv/bin/python" ] || uv venv --quiet --python 3.13 "$home/venv"
uv pip install --quiet --python "$home/venv/bin/python" -r "$here/requirements.txt"
"$home/venv/bin/python" -c "import bpy, scipy, skimage; print('Blender', bpy.app.version_string, 'ready')"
for tool in ffmpeg xvfb-run; do
  command -v "$tool" >/dev/null || echo "MISSING: $tool (apt-get install ffmpeg xvfb)"
done
if [ -x "${GODOT:-$home/godot}" ]; then echo "Godot found"; else echo "MISSING: Godot 4.6.3 at $home/godot"; fi
