extends Node3D
## The board: its ground with natural slopes over the squares, the walls and objects on it, and
## where a square lies. The map holds names only (D-236, D-239); shapes.gd gives them a look.

const Builder := preload("res://builder.gd")
const Shapes := preload("res://shapes.gd")
const Net := preload("res://net.gd")
const Tracks := preload("res://tracks.gd")
const PAINT := preload("res://ground.gdshader")
const PAINT_BEFORE := preload("res://light/ground_before.gdshader")
const WATER := preload("res://surfaces/water.gdshader")

const SIDE := 1.5  ## A square's side in metres (D-236). A level is half of it (D-239).
const LEVEL := SIDE / 2.0
const CELLS := 4  ## Cells of the ground's mesh along a square's side, in a finished place.
const ROUNDER := 6  ## And in a drawn board, whose shore bends more.
const LIFT := 0.04  ## The lines between squares above ground a place draws, so that they show.
const RIM := 5  ## Squares of ground past the board's edge, fading away.
const NONE := Vector3i(-1, -1, -1)
const DROP := 0.15  ## How far a square's water lies below the square itself.
const DEEP := [0.7, 1.2, 1.9, 2.8]  ## How deep it is one square from the shore, two, and so on.
const WADE := 1.2  ## Nobody sinks deeper than this: they swim.
const SALT := ["sand", "beach", "island", "sea", "reef", "deck"]  ## Ground that says that the water is the sea.
const SAND := Color("ddcfb0")  ## Coral sand, on the beach and under the sea.
const SOFT := ["sand", "beach", "island"]  ## Ground that is sand.
const NO_WATER := 99.0  ## Metres to the water's edge where there is none.
const RIVER_BED := Color("8a8068")
const RIVER := {"absorb": Vector3(0.75, 0.32, 0.55), "body": Color("41543a"), "murk": 0.75, "swell": 0.25, "foam_much": 0.4}

const COLOURS := {
	"sand": SAND, "beach": SAND, "island": SAND,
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

var _heights := PackedFloat32Array()  # at the corners of the mesh's cells, of the water where there is some
var _depths := PackedFloat32Array()  # and how far below that the bottom is
var _tints := PackedColorArray()
var _inland := PackedFloat32Array()  # metres from the water's edge
var _sandy := PackedFloat32Array()  # how much of the ground is sand, 0 to 1
var _cells := CELLS
var _across := 0  # corners along x
var _floors: Array[Node3D] = []
var _glass: StandardMaterial3D
var _tracks: Tracks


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
	return _between(_heights, x, z)


## How deep somebody at this place stands in water.
func depth_at(spot: Vector3) -> float:
	if _heights.is_empty() or spot.y > height_at(spot.x, spot.z) + 0.3:  # nothing yet, or on a bridge
		return 0.0
	return minf(_between(_depths, spot.x, spot.z), WADE)


## Somebody walks here, and leaves footprints where there is sand.
func tread(who: String, spot: Vector3) -> void:
	if _tracks and spot.y < height_at(spot.x, spot.z) + 0.3:
		_tracks.tread(who, spot)


## The colour of the sand at a place of the lowest floor and how far it is from the water's edge, or
## nothing when it isn't sand that takes a print.
func sand_at(spot: Vector3) -> Array:
	if not Rect2(0, 0, columns * SIDE, rows * SIDE).has_point(Vector2(spot.x, spot.z)) or _between(_sandy, spot.x, spot.z) < 0.9:
		return []
	var inland := _between(_inland, spot.x, spot.z)
	var at := roundi((spot.z / SIDE + RIM) * _cells) * _across + roundi((spot.x / SIDE + RIM) * _cells)
	return [_tints[at], inland] if inland > 0.9 else []


## What these numbers for the mesh's corners come to at a point between them.
func _between(what: PackedFloat32Array, x: float, z: float) -> float:
	var u := clampf((x / SIDE + RIM) * _cells, 0.0, _across - 1.001)
	var down := what.size() / float(_across)
	var v := clampf((z / SIDE + RIM) * _cells, 0.0, down - 1.001)
	var at := int(v) * _across + int(u)
	var near := lerpf(what[at], what[at + 1], fmod(u, 1.0))
	var far := lerpf(what[at + _across], what[at + _across + 1], fmod(u, 1.0))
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
	_cells = CELLS if model else ROUNDER
	for old in _floors:
		remove_child(old)
		old.queue_free()
	_floors.clear()
	_tracks = null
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
		_depths.resize(model.size())
		for at in model.size():  # a place's water lies at 0
			_depths[at] = maxf(-model[at], 0.0)
			_heights[at] = maxf(model[at], 0.0)
		_lines()
		return
	_floors[0].add_child(_land())
	if not Builder.before and SOFT.any(func(one: String) -> bool: return one in _names()):
		_tracks = Tracks.new()
		_floors[0].add_child(_tracks)
		_tracks.setup(self, _salt())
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
## neighbours along a line that wanders a little, and going on past the rim into the dark.
func _land() -> Node3D:
	_across = (columns + 2 * RIM) * _cells + 1
	var down := (rows + 2 * RIM) * _cells + 1
	var high := PackedFloat32Array()
	var deep := _deep()
	var shore := _shore()
	var tint: Array[Color] = []
	for row in rows:
		for column in columns:
			var square := Vector3i(column, row, 0)
			high.append(top(square) - (DROP if _wet(square) else 0.0))
			tint.append(_bed(square) if deep[row * columns + column] else _colour(square))
	var wander := FastNoiseLite.new()
	wander.frequency = 0.45
	_heights.resize(_across * down)
	_depths.resize(_across * down)
	var points := PackedVector3Array()
	var colours := PackedColorArray()
	var levels := PackedFloat32Array()  # of the water here, or too low to be there
	_sandy.resize(_across * down)
	_inland.resize(_across * down)
	for v in down:
		for u in _across:
			var x := u / float(_cells) - RIM
			var z := v / float(_cells) - RIM
			var c := x - 0.5 + 0.2 * wander.get_noise_2d(x, z)
			var r := z - 0.5 + 0.2 * wander.get_noise_2d(x + 50.0, z)
			var fx := c - floorf(c)
			var fz := r - floorf(r)
			var bx := smoothstep(0.3, 0.7, fx)
			var bz := smoothstep(0.3, 0.7, fz)
			var y := 0.0
			var colour := Color(0, 0, 0, 0)
			var wet := 0.0001
			var under := 0.0
			var level := 0.0
			var sand := 0.0
			var away := 0.0
			for next in 4:
				var right := next % 2
				var lower := next / 2
				var one := clampi(floori(r) + lower, 0, rows - 1) * columns + clampi(floori(c) + right, 0, columns - 1)
				var share := (bx if right else 1.0 - bx) * (bz if lower else 1.0 - bz)
				y += high[one] * share
				colour += tint[one] * share
				sand += share * float(deep[one] > 0.0 or _kind(_ground(Vector3i(one % columns, one / columns, 0))) in SOFT)
				share = 0.0001 + (fx if right else 1.0 - fx) * (fz if lower else 1.0 - fz)
				away += shore[(floori(r) + lower + RIM + 1) * (columns + 2 * RIM + 2) + floori(c) + right + RIM + 1] * share
				if deep[one]:
					wet += share
					under += deep[one] * share
					level += high[one] * share
			var out := maxf(maxf(-x, x - columns), maxf(-z, z - rows))
			under = (under / wet + 0.5 * maxf(out, 0.0)) * smoothstep(0.35, 1.0, wet)
			colour = colour.darkened(0.06 * absf(sin(u * 1.7 + v * 2.3) * cos(u * 0.9 - v * 1.1)))
			colour.a = 1.0 if out <= 0.0 else clampf(0.8 * (1.0 - out / RIM), 0.0, 0.8)
			_heights[v * _across + u] = y
			_depths[v * _across + u] = under
			points.append(Vector3(x * SIDE, y - under, z * SIDE))
			colours.append(colour)
			_sandy[v * _across + u] = sand
			_inland[v * _across + u] = away
			levels.append(level / wet if wet > 0.0002 else -INF)
	var normals := PackedVector3Array()
	var above := PackedVector2Array()  # how far above the water it lies, and how far from its edge
	var kinds := PackedVector2Array()
	var corners := PackedInt32Array()
	var cell := SIDE / _cells
	for v in down:
		for u in _across:
			var at := v * _across + u
			var dx := points[at + mini(1, _across - 1 - u)].y - points[at - mini(1, u)].y
			var dz := points[at + _across * mini(1, down - 1 - v)].y - points[at - _across * mini(1, v)].y
			normals.append(Vector3(-dx, 2.0 * cell, -dz).normalized())
			kinds.append(Vector2(_sandy[at], 0))
			above.append(Vector2(minf(points[at].y - levels[at], 9.0), _inland[at]))
			if u < _across - 1 and v < down - 1:
				corners.append_array([at, at + 1, at + _across, at + 1, at + _across + 1, at + _across])
	_tints = colours
	var material := ShaderMaterial.new()
	material.shader = PAINT_BEFORE if Builder.before else PAINT
	if levels.count(-INF) == levels.size():
		return _shape(points, normals, colours, above, corners, material, kinds)
	material.set_shader_parameter("tide", float(_salt()))
	var water := _water(points, levels, colours)
	for at in points.size():  # the outermost corners, which cannot be seen, go on as the bottom far out
		var u := at % _across
		var v := at / _across
		points[at] += Vector3(int(u == _across - 1) - int(u == 0), 0, int(v == down - 1) - int(v == 0)) * 60.0
	var out := _shape(points, normals, colours, above, corners, material, kinds)
	out.add_child(water)
	return out


func _shape(points: PackedVector3Array, normals: PackedVector3Array, colours: PackedColorArray, marks: PackedVector2Array, corners: PackedInt32Array, material: ShaderMaterial, kinds := PackedVector2Array()) -> MeshInstance3D:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_COLOR] = colours
	arrays[Mesh.ARRAY_TEX_UV2] = marks
	if kinds:
		arrays[Mesh.ARRAY_TEX_UV] = kinds
	arrays[Mesh.ARRAY_INDEX] = corners
	var out := MeshInstance3D.new()
	out.mesh = ArrayMesh.new()
	out.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	out.material_override = material
	return out


## How deep the water is on each square of the lowest floor, 0 where there is none: deeper the
## further it is from the shore.
func _deep() -> PackedFloat32Array:
	var out := PackedFloat32Array()
	for row in rows:
		for column in columns:
			var far := 0
			while far < DEEP.size() and not Builder.before and _all_wet(column, row, far):
				far += 1
			out.append(DEEP[far - 1] if far else 0.0)
	return out


## How far each square of the lowest floor is from the water's edge, in metres, and less than 0 for
## a wet one. Only the squares nearby count. There are RIM + 1 more squares on each side of the
## board, which are as wet as the board's own beside them.
func _shore() -> PackedFloat32Array:
	var wide := columns + 2 * RIM + 2
	var high := rows + 2 * RIM + 2
	var wet := PackedByteArray()
	var out := PackedFloat32Array()
	for at in wide * high:
		wet.append(_wet(Vector3i(clampi(at % wide - RIM - 1, 0, columns - 1), clampi(at / wide - RIM - 1, 0, rows - 1), 0)))
		out.append(-NO_WATER if wet[at] else NO_WATER)
	for at in wide * high:
		var column := at % wide
		var row := at / wide
		if (column == 0 or wet[at - 1] == wet[at]) and (column == wide - 1 or wet[at + 1] == wet[at]) and (row == 0 or wet[at - wide] == wet[at]) and (row == high - 1 or wet[at + wide] == wet[at]):
			continue  # it isn't at the edge
		for down in range(maxi(0, row - 3), mini(high, row + 4)):
			for across in range(maxi(0, column - 3), mini(wide, column + 4)):
				var other := down * wide + across
				if wet[other] != wet[at]:
					var near := minf(absf(out[other]), (Vector2(across - column, down - row).length() - 0.5) * SIDE)
					out[other] = -near if wet[other] else near
	return out


func _all_wet(column: int, row: int, far: int) -> bool:
	for down in range(maxi(0, row - far), mini(rows, row + far + 1)):
		for across in range(maxi(0, column - far), mini(columns, column + far + 1)):
			if not _wet(Vector3i(across, down, 0)):
				return false
	return true


## Whether the water here is the sea, or a river or a lake.
func _salt() -> bool:
	return SALT.any(func(one: String) -> bool: return one in _names())


## The names of all the ground there is on this map, and the kinds they count as.
func _names() -> Array:
	var own: Array = (map.get("tags", {}) as Dictionary).values() + [map.get("environment", "")]
	return own + own.map(func(one: Variant) -> String: return _kind(str(one)))


func _bed(square: Vector3i) -> Color:
	return (SAND if _salt() else RIVER_BED).darkened(0.05 * absf(sin(square.x * 12.9 + square.y * 78.2)))


## The water, on the same corners as the ground. Beside a wet square it runs in under the land.
func _water(ground: PackedVector3Array, levels: PackedFloat32Array, colours: PackedColorArray) -> MeshInstance3D:
	var points := PackedVector3Array()
	var normals := PackedVector3Array()
	var marks := PackedVector2Array()
	var corners := PackedInt32Array()
	for at in ground.size():
		var level := maxf(levels[at], -99.0)
		points.append(Vector3(ground[at].x, level, ground[at].z))
		normals.append(Vector3.UP)
		marks.append(Vector2(level - ground[at].y, 1.5))
		if at % _across and at >= _across and [at, at - 1, at - _across, at - _across - 1].all(func(one: int) -> bool: return levels[one] > -99.0):
			corners.append_array([at - _across - 1, at - _across, at - 1, at - _across, at, at - 1])
	var material := ShaderMaterial.new()
	material.shader = WATER
	material.render_priority = -1  # whatever is marked on the squares is drawn over it
	material.set_shader_parameter("side", SIDE)
	if not _salt():
		for setting: String in RIVER:
			material.set_shader_parameter(setting, RIVER[setting])
	var out := _shape(points, normals, colours, marks, corners, material)
	out.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	out.add_child(_net(material, marks, points))
	return out


## The light that the waves gather on the bottom.
func _net(water: ShaderMaterial, marks: PackedVector2Array, points: PackedVector3Array) -> Net:
	var depths := Image.create_empty(_across, marks.size() / _across, false, Image.FORMAT_RH)
	var wet: Array[Vector3] = []
	for at in marks.size():
		depths.set_pixel(at % _across, at / _across, Color(clampf(marks[at].x, 0.0, 9.0), 0, 0))
		if marks[at].x > 0.0:
			wet.append(points[at])
	var cell := SIDE / _cells
	var net := Net.new()
	net.setup(water, wet, ImageTexture.create_from_image(depths), Rect2(Vector2.ONE * (-RIM * SIDE - cell / 2.0), Vector2(depths.get_size()) * cell), 1.0 if _salt() else float(RIVER.swell))
	return net


## The lines between the squares, over ground that a finished place draws. Each is dark with a pale
## line along it, so that it shows on dark stone and on pale sand.
func _lines() -> void:
	for ink: Array in [[Color(0, 0, 0, 0.32), -0.025, 0.012], [Color(1, 0.97, 0.88, 0.2), 0.012, 0.03]]:
		_floors[0].add_child(_line_mesh(ink[0], ink[1], ink[2]))


func _line_mesh(colour: Color, near: float, far: float) -> MeshInstance3D:
	var points := PackedVector3Array()
	for along in 2:  # first the lines that go from west to east
		for line in ([rows, columns][along] as int) + 1:
			for step in ([columns, rows][along] as int) * _cells:
				var ends: Array[Vector3] = []
				for corner: Vector2 in [Vector2(0, near), Vector2(1, near), Vector2(1, far), Vector2(0, far)]:
					var spot := Vector2((step + corner.x) * SIDE / _cells, line * SIDE + corner.y)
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
