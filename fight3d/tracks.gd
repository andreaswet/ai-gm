extends MultiMeshInstance3D
## Footprints in the sand of a drawn board: old ones that somebody left, and those of whoever
## walks there now. Once there are too many, the new ones take the place of the oldest.

const SHADER := preload("res://surfaces/print.gdshader")
const MOST := 600
const STRIDE := 0.62  ## Metres from one foot to the next.
const ASIDE := 0.085  ## And how far each lies from the middle of the way.
const WALKS := 4  ## Old trails on a board, if they find sand to go on.

var _next := 0
var _last := {}  # by who walks: where the last print is, and the foot that made it
var _ground: Node3D


## Clears the board and leaves old trails on it, the same ones each time for the same map.
func setup(ground: Node3D, salt: bool) -> void:
	_ground = ground
	_next = 0
	_last.clear()
	var sole := PlaneMesh.new()
	sole.size = Vector2(0.17, 0.36)
	var material := ShaderMaterial.new()
	material.shader = SHADER
	material.render_priority = -2  # under the marks on the squares and under the water
	material.set_shader_parameter("tide", float(salt))
	multimesh = MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.use_colors = true
	multimesh.use_custom_data = true
	multimesh.mesh = sole
	multimesh.instance_count = MOST
	multimesh.visible_instance_count = 0
	material_override = material
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var dice := RandomNumberGenerator.new()
	dice.seed = hash(ground.map.rows)
	for walk in WALKS:
		var spot: Vector3 = Vector3(dice.randf() * ground.columns, 0, dice.randf() * ground.rows) * ground.SIDE
		var heading := dice.randf() * TAU
		for step in 40:
			tread(walk, spot)
			heading += dice.randf_range(-0.22, 0.22)
			spot += Vector3(sin(heading), 0, cos(heading)) * STRIDE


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
	var side := (-way).cross(up).normalized() * -1.0
	spot.y = _ground.height_at(spot.x, spot.z) + 0.006
	multimesh.set_instance_transform(_next, Transform3D(Basis(side, up, side.cross(up)), spot))
	multimesh.set_instance_color(_next, sand[0])
	multimesh.set_instance_custom_data(_next, Color(sand[1], foot, 0, 0))
	_next = (_next + 1) % MOST
	multimesh.visible_instance_count = maxi(multimesh.visible_instance_count, _next)
