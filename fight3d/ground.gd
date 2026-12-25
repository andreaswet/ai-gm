extends Node3D
## The board: its ground with natural slopes over the squares, the walls and objects on it, and
## where a square lies. The map holds names only (D-236, D-239); shapes.gd gives them a look.

const Builder := preload("res://builder.gd")
const Shapes := preload("res://shapes.gd")
const PAINT := preload("res://ground.gdshader")
const PAINT_BEFORE := preload("res://light/ground_before.gdshader")

const SIDE := 1.5  ## A square's side in metres (D-236). A level is half of it (D-239).
const LEVEL := SIDE / 2.0
const CELLS := 4  ## Cells of the ground's mesh along a square's side.
const LIFT := 0.04  ## The lines between squares above ground a place draws, so that they show.
const RIM := 5  ## Squares of ground past the board's edge, fading away.
const NONE := Vector3i(-1, -1, -1)

const COLOURS := {
	"sand": Color("d3b983"), "beach": Color("d3b983"), "island": Color("d3b983"),
	"water": Color("3f7f95"), "sea": Color("3f7f95"), "reef": Color("3f7f95"),
	"grass": Color("73894a"), "rough": Color("6f6a45"), "dirt": Color("8a6d4b"),
	"mud": Color("66503a"), "road": Color("a08a68"), "gravel": Color("948b7c"),
	"stone": Color("8f887c"), "rock": Color("857c70"), "cave": Color("6d665e"),
	"snow": Color("dfe4e6"), "ice": Color("bcd6de"), "deck": Color("a17a4e"),
	"hold": Color("80603f"), "cabin": Color("8f6a45"),
	"floorboards": Color("a17a4e"), "hall": Color("a08a6c"), "cramped": Color("7d6a50"),
	"door": Color("7a5b3c"), "ascent": Color("a9977a"),
}
const GRASS := Color("73894a")
const FIXED := {"+": "door", "^": "ascent"}

var map := {}
var columns := 0
var rows := 0

var _heights := PackedFloat32Array()  # at the corners of the mesh's cells
var _across := 0  # corners along x
var _floors: Array[Node3D] = []
var _glass: StandardMaterial3D


# -- names of squares -------------------------------------------------------------------------


## "D8/1" as column, row and floor, counted from 0.
static func parse(square: String) -> Vector3i:
	var bar := square.find("/")
	var up := int(square.substr(bar + 1)) if bar >= 0 else 0
	var flat := square.substr(0, bar) if bar >= 0 else square
	var column := 0
	var at := 0
	while at < flat.length() and flat.unicode_at(at) >= 65:
		column = column * 26 + flat.unicode_at(at) - 64
		at += 1
	return Vector3i(column - 1, int(flat.substr(at)) - 1, up)


static func name_of(square: Vector3i) -> String:
	var letters := ""
	var left := square.x
	while left >= 0:
		letters = char(65 + left % 26) + letters
		left = floori(left / 26.0) - 1
	var flat := letters + str(square.y + 1)
	return flat + "/" + str(square.z) if square.z else flat


# -- where things are -------------------------------------------------------------------------


## The middle of a square, on its ground.
func place(square: Vector3i) -> Vector3:
	var x := (square.x + 0.5) * SIDE
	var z := (square.y + 0.5) * SIDE
	return Vector3(x, top(square) if square.z else height_at(x, z), z)


## How high a square lies, slopes left out.
func top(square: Vector3i) -> float:
	var lines: Array = _floor(square.z).get("heights", [])
	if lines.is_empty():
		return 0.0
	var digit := (lines[square.y] as String).unicode_at(square.x)
	return (digit - 48 if digit < 58 else digit - 87) * LEVEL


## The height of the lowest floor's ground at any point, as it is drawn.
func height_at(x: float, z: float) -> float:
	var u := clampf((x / SIDE + RIM) * CELLS, 0.0, _across - 1.001)
	var down := _heights.size() / float(_across)
	var v := clampf((z / SIDE + RIM) * CELLS, 0.0, down - 1.001)
	var at := int(v) * _across + int(u)
	var near := lerpf(_heights[at], _heights[at + 1], fmod(u, 1.0))
	var far := lerpf(_heights[at + _across], _heights[at + _across + 1], fmod(u, 1.0))
	return lerpf(near, far, fmod(v, 1.0))


func inside(square: Vector3i) -> bool:
	if square.x < 0 or square.y < 0 or square.x >= columns or square.y >= rows:
		return false
	return square.z == 0 or (_floor(square.z).rows[square.y] as String)[square.x] != "_"


## How many corners the mesh of this map's ground has.
static func corners(of: Dictionary) -> int:
	return (((of.rows[0] as String).length() + 2 * RIM) * CELLS + 1) * ((of.rows.size() + 2 * RIM) * CELLS + 1)


func middle() -> Vector3:
	return Vector3(columns, 0, rows) * SIDE / 2.0


## The square a ray meets first, or NONE. ``shown`` is the highest floor that isn't see-through;
## a square above it counts only when it is one of ``ways``.
func pick(from: Vector3, along: Vector3, shown: int, ways: Dictionary) -> Vector3i:
	for up in range(_floors.size() - 1, 0, -1):
		var seen := {}
		for row in rows:
			for column in columns:
				var square := Vector3i(column, row, up)
				if inside(square):
					seen[top(square)] = true
		for high: float in seen:
			var spot := from + along * ((high - from.y) / along.y)
			var square := Vector3i(floori(spot.x / SIDE), floori(spot.z / SIDE), up)
			if inside(square) and top(square) == high and (up <= shown or ways.has(name_of(square))):
				return square
	var spot := from
	for step in 800:
		if spot.y <= height_at(spot.x, spot.z):
			var square := Vector3i(floori(spot.x / SIDE), floori(spot.z / SIDE), 0)
			return square if inside(square) else NONE
		spot += along * clampf((spot.y - height_at(spot.x, spot.z)) * 0.5, 0.05, 2.0)
	return NONE


## Floors above this one turn to glass, so that who is below them is seen.
func show_floor(shown: int) -> void:
	for up in _floors.size():
		for part in _floors[up].get_children():
			var many := part as MultiMeshInstance3D
			if many == null:
				continue
			many.material_override = _glass if up > shown else null
			var shadow := GeometryInstance3D.SHADOW_CASTING_SETTING_OFF if up > shown else GeometryInstance3D.SHADOW_CASTING_SETTING_ON
			many.cast_shadow = shadow


# -- building ---------------------------------------------------------------------------------


## With ``model``, a place that has this board, only the lines between the squares are drawn here.
func build(fresh: Dictionary, setting: String, model: PackedFloat32Array) -> void:
	map = fresh
	columns = (map.rows[0] as String).length()
	rows = map.rows.size()
	for old in _floors:
		remove_child(old)
		old.queue_free()
	_floors.clear()
	if _glass == null:
		_glass = StandardMaterial3D.new()
		_glass.albedo_color = Color(0.75, 0.68, 0.58, 0.16)
		_glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_glass.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	var things: Array[Dictionary] = []  # by floor: each mesh with its places
	for up in 1 + (map.get("floors", []) as Array).size():
		_floors.append(Node3D.new())
		add_child(_floors[up])
		things.append({})
	if model:
		_across = (columns + 2 * RIM) * CELLS + 1
		_heights = model
		_lines()
		return
	_floors[0].add_child(_land())
	for up in range(1, _floors.size()):
		_slabs(up, things[up])
	_blocks(things, setting)
	_objects(things, setting)
	_edges(things, setting)
	_links(things)
	for up in _floors.size():
		for mesh: Mesh in things[up]:
			_floors[up].add_child(_scatter(mesh, things[up][mesh]))


func _floor(up: int) -> Dictionary:
	return map.floors[up - 1] if up else map


func _kind(thing: String) -> String:
	return (map.get("counts_as", {}) as Dictionary).get(thing, thing)


## What a square's ground is called: its own name, or what the whole place is.
func _ground(square: Vector3i) -> String:
	var mark := (_floor(square.z).rows[square.y] as String)[square.x]
	var own: String = FIXED.get(mark, (map.get("tags", {}) as Dictionary).get(mark, ""))
	return own if own else str(map.get("environment", ""))


func _colour(square: Vector3i) -> Color:
	var called := _ground(square)
	var plain := Color("a17a4e") if square.z else GRASS
	var found: Color = COLOURS.get(called, COLOURS.get(_kind(called), plain))
	# No two squares are quite alike.
	return found.darkened(0.05 * absf(sin(square.x * 12.9 + square.y * 78.2)))


func _wet(square: Vector3i) -> bool:
	return _kind(_ground(square)) in ["water", "sea", "reef"]


## The lowest floor's ground as one mesh: flat in the middle of each square, sloping to its
## neighbours, and going on past the rim into the dark.
func _land() -> MeshInstance3D:
	_across = (columns + 2 * RIM) * CELLS + 1
	var down := (rows + 2 * RIM) * CELLS + 1
	var high := PackedFloat32Array()
	var tint: Array[Color] = []
	for row in rows:
		for column in columns:
			var square := Vector3i(column, row, 0)
			high.append(top(square) - (0.18 if _wet(square) else 0.0))
			tint.append(_colour(square))
	_heights.resize(_across * down)
	var points := PackedVector3Array()
	var colours := PackedColorArray()
	points.resize(_across * down)
	colours.resize(_across * down)
	for v in down:
		var z := v / float(CELLS) - RIM
		var r := floori(z - 0.5)
		var by := smoothstep(0.3, 0.7, z - 0.5 - r)
		var upper := clampi(r, 0, rows - 1) * columns
		var lower := clampi(r + 1, 0, rows - 1) * columns
		for u in _across:
			var x := u / float(CELLS) - RIM
			var c := floori(x - 0.5)
			var bx := smoothstep(0.3, 0.7, x - 0.5 - c)
			var left := clampi(c, 0, columns - 1)
			var right := clampi(c + 1, 0, columns - 1)
			var y := lerpf(lerpf(high[upper + left], high[upper + right], bx), lerpf(high[lower + left], high[lower + right], bx), by)
			var colour := tint[upper + left].lerp(tint[upper + right], bx).lerp(tint[lower + left].lerp(tint[lower + right], bx), by)
			var out := maxf(maxf(-x, x - columns), maxf(-z, z - rows))
			colour = colour.darkened(0.06 * absf(sin(u * 1.7 + v * 2.3) * cos(u * 0.9 - v * 1.1)))
			colour.a = 1.0 if out <= 0.0 else clampf(0.8 * (1.0 - out / RIM), 0.0, 0.8)
			var at := v * _across + u
			_heights[at] = y
			points[at] = Vector3(x * SIDE, y, z * SIDE)
			colours[at] = colour
	var normals := PackedVector3Array()
	normals.resize(points.size())
	var corners := PackedInt32Array()
	var cell := SIDE / CELLS
	for v in down:
		for u in _across:
			var at := v * _across + u
			var dx := _heights[at + mini(1, _across - 1 - u)] - _heights[at - mini(1, u)]
			var dz := _heights[at + _across * mini(1, down - 1 - v)] - _heights[at - _across * mini(1, v)]
			normals[at] = Vector3(-dx, 2.0 * cell, -dz).normalized()
			if u < _across - 1 and v < down - 1:
				corners.append_array([at, at + 1, at + _across, at + 1, at + _across + 1, at + _across])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_COLOR] = colours
	arrays[Mesh.ARRAY_INDEX] = corners
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	var material := ShaderMaterial.new()
	material.shader = PAINT_BEFORE if Builder.before else PAINT
	mesh.surface_set_material(0, material)
	var out := MeshInstance3D.new()
	out.mesh = mesh
	return out


## The lines between the squares, over ground that a finished place draws. Each is dark with a pale
## line along it, so that it shows on dark stone and on pale sand.
func _lines() -> void:
	for ink: Array in [[Color(0, 0, 0, 0.32), -0.025, 0.012], [Color(1, 0.97, 0.88, 0.2), 0.012, 0.03]]:
		_floors[0].add_child(_line_mesh(ink[0], ink[1], ink[2]))


func _line_mesh(colour: Color, near: float, far: float) -> MeshInstance3D:
	var points := PackedVector3Array()
	for along in 2:  # first the lines that go from west to east
		for line in ([rows, columns][along] as int) + 1:
			for step in ([columns, rows][along] as int) * CELLS:
				var ends: Array[Vector3] = []
				for corner: Vector2 in [Vector2(0, near), Vector2(1, near), Vector2(1, far), Vector2(0, far)]:
					var spot := Vector2((step + corner.x) * SIDE / CELLS, line * SIDE + corner.y)
					if along:
						spot = Vector2(spot.y, spot.x)
					ends.append(Vector3(spot.x, height_at(spot.x, spot.y) + LIFT, spot.y))
				points.append_array([ends[0], ends[1], ends[2], ends[0], ends[2], ends[3]])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	var out := MeshInstance3D.new()
	out.mesh = ArrayMesh.new()
	out.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	out.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var ink := StandardMaterial3D.new()
	ink.albedo_color = colour
	ink.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ink.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ink.cull_mode = BaseMaterial3D.CULL_DISABLED
	out.material_override = ink
	return out


## An upper floor, a slab to each square that has one.
func _slabs(up: int, things: Dictionary) -> void:
	var made := {}
	for row in rows:
		for column in columns:
			var square := Vector3i(column, row, up)
			if not inside(square):
				continue
			var called := _ground(square)
			if not made.has(called):
				var slab := Builder.new()
				slab.box(Vector3(SIDE - 0.03, 0.14, SIDE - 0.03), Vector3(0, -0.07, 0), _colour(square))
				made[called] = slab.mesh()
			_put(things, made[called], Transform3D(Basis(), place(square)))


## The squares nobody can enter, drawn as blocks of wall.
func _blocks(things: Array[Dictionary], setting: String) -> void:
	for up in _floors.size():
		for row in rows:
			for column in columns:
				if (_floor(up).rows[row] as String)[column] == "#":
					var spot := place(Vector3i(column, row, up))
					_put(things[up], Shapes.of("wall", "wall", setting), Transform3D(Basis(), spot))


func _objects(things: Array[Dictionary], setting: String) -> void:
	for thing: Dictionary in map.get("objects", []):
		var square := parse(thing.at)
		var called: String = thing.name
		var kind := _kind(called)
		# Trees and rocks stand each their own way; what people built stands straight.
		var turned := (square.x * 7 + square.y * 13) % 16 * TAU / 16.0
		var wild := kind in ["tree", "bush"] or called.contains("rock")
		var turned_to := Basis(Vector3.UP, turned if wild else 0.0)
		_put(things[square.z], Shapes.of(called, kind, setting), Transform3D(turned_to, place(square)))


func _edges(things: Array[Dictionary], setting: String) -> void:
	var edges: Dictionary = map.get("edges", {})
	for called: String in edges:
		for line: String in edges[called]:
			var square := parse(line.left(-1))
			var side := line.right(1)
			var shift: Vector3i = {"n": Vector3i(0, -1, 0), "s": Vector3i(0, 1, 0), "w": Vector3i(-1, 0, 0), "e": Vector3i(1, 0, 0)}[side]
			var other := square + shift
			var spot := Vector3(square.x + 0.5 + shift.x / 2.0, 0, square.y + 0.5 + shift.y / 2.0) * SIDE
			# On a slope it stands on the higher side and reaches down past the lower one.
			spot.y = maxf(top(square), top(other) if inside(other) else 0.0)
			var turned_to := Basis(Vector3.UP, PI / 2.0 if shift.x else 0.0)
			_put(things[square.z], Shapes.of(called, _kind(called), setting, true), Transform3D(turned_to, spot))


func _links(things: Array[Dictionary]) -> void:
	var links: Dictionary = map.get("links", {})
	for called: String in links:
		for ends: Array in links[called]:
			var low := parse(ends[0])
			var high := parse(ends[1])
			if top(low) > top(high):
				var swap := low
				low = high
				high = swap
			var from := place(low)
			var to := place(high)
			if from.distance_to(to) < 0.1:
				continue
			var up := Vector3.UP if absf((to - from).normalized().y) < 0.99 else Vector3.BACK
			var turned_to := Basis.looking_at(to - from, up) * Basis.from_scale(Vector3(1, 1, from.distance_to(to)))
			_put(things[low.z], Shapes.way(called), Transform3D(turned_to, from))


func _put(things: Dictionary, mesh: Mesh, at: Transform3D) -> void:
	things.get_or_add(mesh, []).append(at)


## Every copy of one mesh in one draw.
func _scatter(mesh: Mesh, places: Array) -> MultiMeshInstance3D:
	var many := MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.mesh = mesh
	many.instance_count = places.size()
	for at in places.size():
		many.set_instance_transform(at, places[at])
	var out := MultiMeshInstance3D.new()
	out.multimesh = many
	return out
