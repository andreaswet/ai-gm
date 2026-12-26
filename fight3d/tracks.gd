extends MeshInstance3D
## Footprints in the sand of a drawn board: old ones that somebody left, and those of whoever
## walks there now. Once there are too many, the new ones take the place of the oldest.

const SHADER := preload("res://surfaces/print.gdshader")
const MOST := 600
const SIZE := Vector2(0.17, 0.36)
const STRIDE := 0.62  ## Metres from one foot to the next.
const ASIDE := 0.085  ## And how far each lies from the middle of the way.
const WALKS := 4  ## Old trails on a board, if they find sand to go on.
const WORN := 0.5  ## What the wind left of how deep those were.
const EDGES := [Vector2(-0.5, -0.5), Vector2(0.5, -0.5), Vector2(-0.5, 0.5), Vector2(0.5, -0.5), Vector2(0.5, 0.5), Vector2(-0.5, 0.5)]

var _next := 0
var _last := {}  # by who walks: where the last print is, and the foot that made it
var _ground: Node3D
var _deep := 1.0  # how deep the prints made now are, 0 to 1
var _new := false  # prints that aren't drawn yet
var _parts := []  # the mesh's lists


## Clears the board and leaves old trails on it, the same ones each time for the same map.
func setup(ground: Node3D, salt: bool) -> void:
	_ground = ground
	_parts.resize(Mesh.ARRAY_MAX)
	_parts[Mesh.ARRAY_VERTEX] = PackedVector3Array()
	_parts[Mesh.ARRAY_NORMAL] = PackedVector3Array()
	_parts[Mesh.ARRAY_TANGENT] = PackedFloat32Array()
	_parts[Mesh.ARRAY_COLOR] = PackedColorArray()
	_parts[Mesh.ARRAY_TEX_UV] = PackedVector2Array()  # metres from the middle of the foot
	_parts[Mesh.ARRAY_TEX_UV2] = PackedVector2Array()  # metres from the water's edge, and how deep
	mesh = ArrayMesh.new()
	var material := ShaderMaterial.new()
	material.shader = SHADER
	material.render_priority = -2  # under the marks on the squares and under the water
	material.set_shader_parameter("tide", float(salt))
	material_override = material
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var dice := RandomNumberGenerator.new()
	dice.seed = hash(ground.map.rows)
	_deep = WORN
	for walk in WALKS:
		var spot: Vector3 = Vector3(dice.randf() * ground.columns, 0, dice.randf() * ground.rows) * ground.SIDE
		var heading := dice.randf() * TAU
		for step in 40:
			tread(walk, spot)
			heading += dice.randf_range(-0.22, 0.22)
			spot += Vector3(sin(heading), 0, cos(heading)) * STRIDE
	_deep = 1.0


func _process(_delta: float) -> void:
	if _new:
		_new = false
		mesh.clear_surfaces()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, _parts)


## Somebody has come this far. Leaves the prints since the last one.
func tread(who: Variant, spot: Vector3) -> void:
	var flat := Vector3(spot.x, 0, spot.z)
	var last: Array = _last.get(who, [])
	if last.is_empty() or flat.distance_to(last[0]) > 4.0:  # it is new here
		_last[who] = [flat, 1.0]
		return
	while flat.distance_to(last[0]) >= STRIDE:
		var way: Vector3 = (flat - last[0]).normalized()
		last[0] += way * STRIDE
		last[1] = -last[1]
		_press(last[0] + way.cross(Vector3.UP) * ASIDE * last[1], way, last[1])


func _press(spot: Vector3, way: Vector3, foot: float) -> void:
	var sand: Array = _ground.sand_at(spot)
	if sand.is_empty():
		return
	var up := Vector3(_ground.height_at(spot.x - 0.2, spot.z) - _ground.height_at(spot.x + 0.2, spot.z), 0.4, _ground.height_at(spot.x, spot.z - 0.2) - _ground.height_at(spot.x, spot.z + 0.2)).normalized()
	var side := way.cross(up).normalized()
	spot.y = _ground.height_at(spot.x, spot.z) + 0.006
	var at := _next * EDGES.size()
	_next = (_next + 1) % MOST
	if at == _parts[Mesh.ARRAY_VERTEX].size():
		for part in _parts:
			if part != null:
				part.resize(part.size() + EDGES.size() * (4 if part is PackedFloat32Array else 1))
	for edge: Vector2 in EDGES:
		var on := edge * SIZE
		_parts[Mesh.ARRAY_VERTEX][at] = spot + side * on.x + side.cross(up) * on.y
		_parts[Mesh.ARRAY_NORMAL][at] = up
		for one in 4:
			_parts[Mesh.ARRAY_TANGENT][at * 4 + one] = side[one] if one < 3 else 1.0
		_parts[Mesh.ARRAY_COLOR][at] = sand[0]
		_parts[Mesh.ARRAY_TEX_UV][at] = Vector2(on.x * foot, on.y)
		_parts[Mesh.ARRAY_TEX_UV2][at] = Vector2(sand[1], _deep)
		at += 1
	_new = true
