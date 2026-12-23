# Benchmark

Four characters that together cover what goes wrong most: a human with an open face and a cloak, a dwarf with other proportions and a beard, a mallard with feathers and a bill, a wolfkin with fur, a long coat and a tail. Their recipes are in `characters/`.

Their pictures and finished models aren't in the repo, which is public. They are in the project files:

```
/mnt/project-files/3d-characters/benchmark/
  pictures/NAME/front.png, back.png
  first-versions/NAME.glb      before this skill
  v1.0.0/NAME.glb              approved models, one folder per version
  courtyard.glb                the lit place for fights
```

```
S=/mnt/project-files/3d-characters/benchmark
$PY benchmarks/run.py OUT --before $S/v1.0.0
$PY scripts/fight_film.py benchmarks/fight.json OUT/fight.mp4 --built OUT --place $S/courtyard.glb
python3 scripts/godot_check.py OUT/*/NAME.glb ...
```

The first takes about 4 minutes and prints which numbers got better or worse than `results.json`. Then compare `review/before_after.jpg` and `close.jpg` of all four by eye. The fight film takes about 3 minutes.

After Andreas has approved a new version: copy its models into a new folder, run once more with `--accept VERSION`, and write the changelog.

**New benchmark character?** Only if it shows a kind of fault the four can't, and take one out if it has become pointless. Every character makes each test longer.
