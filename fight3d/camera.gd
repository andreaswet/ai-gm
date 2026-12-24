extends Camera3D
## The planning camera: it looks down at 45 to 55 degrees, is turned and moved by hand,
## keeps its angle between turns, and slides only when what happens would be out of sight.
## For a kill or a big blow it goes low and close, and comes back.

const FOV := 34.0
const NEAREST := 9.0
const FARTHEST := 60.0

var clear_part := Rect2(0, 0, 1, 1)  ## The part of the window no panel covers.
var limits := Rect2()  ## The board, which the camera never leaves.

var _yaw := 0.0
var _aim := Vector3.ZERO
var _aim_now := Vector3.ZERO
var _far := 24.0
var _far_now := 24.0
var _part_now := Rect2(0, 0, 1, 1)
var _close := Transform3D()  # where the close shot is taken from
var _is_close := false
var _closeness := 0.0


func _ready() -> void:
	fov = FOV
	near = 0.2
	far = 220.0


## Looks at all these at once, straight away, from as near as shows them all.
func frame(spots: Array[Vector3]) -> void:
	if spots.is_empty():
		return
	var box := AABB(spots[0], Vector3.ZERO)
	for spot in spots:
		box = box.expand(spot)
	_aim = box.get_center()
	_aim_now = _aim
	_part_now = clear_part
	_far = 16.0
	while true:
		_far_now = _far
		_place()
		if _far >= FARTHEST or spots.all(_in_sight):
			return
		_far += 1.0


## Slides so that all these are in sight; stays put when they are already. It is judged by where
## the camera comes to rest, as it may still be on its way there.
func ensure(spots: Array[Vector3]) -> void:
	var now := [_aim_now, _far_now, _part_now, _closeness]
	_aim_now = _aim
	_far_now = _far
	_part_now = clear_part
	_closeness = 0.0
	_place()
	if not spots.all(_in_sight):
		_aim = Vector3.ZERO
		for spot in spots:
			_aim += spot / spots.size()
	_aim_now = now[0]
	_far_now = now[1]
	_part_now = now[2]
	_closeness = now[3]
	_place()


## Whether someone who stands there is well inside the free part of the window.
func _in_sight(spot: Vector3) -> bool:
	var window := get_viewport().get_visible_rect().size
	var room := Rect2(clear_part.position + clear_part.size * 0.05, clear_part.size * 0.9)
	var feet := unproject_position(spot) / window
	var head := unproject_position(spot + Vector3.UP * 1.9) / window
	return not is_position_behind(spot) and room.has_point(feet) and room.has_point(head)


## Goes low and close beside two who fight.
func close(one: Vector3, two: Vector3) -> void:
	var middle := (one + two) / 2.0 + Vector3.UP * 0.95
	var along := (two - one) * Vector3(1, 0, 1)
	var side := along.cross(Vector3.UP).normalized() if along.length() > 0.1 else Vector3.BACK
	if side.dot(global_position - middle) < 0.0:
		side = -side
	var back := 3.6 + along.length() * 0.7
	var from := middle + (side * 0.94 + along.normalized() * -0.34) * back + Vector3.UP * 0.75
	_close = Transform3D(Basis(), from).looking_at(middle + Vector3.DOWN * 0.35)
	_is_close = true


## Where the close shot is taken from.
func close_spot() -> Vector3:
	return _close.origin


func open() -> void:
	_is_close = false


func turn(by: float) -> void:
	_yaw -= by * 0.008


func slide(by: Vector2) -> void:
	var scale_now := 2.0 * _far_now * tan(deg_to_rad(FOV) / 2.0) / get_viewport().get_visible_rect().size.y
	_aim += Basis(Vector3.UP, _yaw) * Vector3(-by.x, 0, -by.y * 1.25) * scale_now
	_aim.x = clampf(_aim.x, limits.position.x, limits.end.x)
	_aim.z = clampf(_aim.z, limits.position.y, limits.end.y)
	_aim_now = _aim


func zoom(steps: float) -> void:
	_far = clampf(_far * pow(1.12, steps), NEAREST, FARTHEST)


## Two fingers: the board turns and grows with them. Each is the way from one to the other.
func pinch(was: Vector2, now: Vector2) -> void:
	if was.length() < 1.0 or now.length() < 1.0:
		return
	_yaw += was.angle_to(now)
	_far = clampf(_far * was.length() / now.length(), NEAREST, FARTHEST)


## Whether it still moves by itself.
func moving() -> bool:
	return _aim_now.distance_to(_aim) > 0.01 or absf(_far - _far_now) > 0.01 or _closeness > 0.0


func _process(delta: float) -> void:
	var soft := 1.0 - exp(-delta * 9.0)
	_aim_now = _aim_now.lerp(_aim, soft)
	_far_now = lerpf(_far_now, _far, soft)
	_part_now.position = _part_now.position.lerp(clear_part.position, soft)
	_part_now.size = _part_now.size.lerp(clear_part.size, soft)
	_closeness = move_toward(_closeness, 1.0 if _is_close else 0.0, delta * 4.0)
	_place()


func _place() -> void:
	var pitch := deg_to_rad(lerpf(45.0, 55.0, inverse_lerp(NEAREST, FARTHEST, _far_now)))
	var from := Basis(Vector3.UP, _yaw) * Vector3(0, sin(pitch), cos(pitch)) * _far_now
	var high := Transform3D(Basis(), _aim_now + from).looking_at(_aim_now)
	var ease_now := smoothstep(0.0, 1.0, _closeness)
	transform = high.interpolate_with(_close, ease_now)
	# What it looks at stands in the middle of the free part of the window.
	var window := get_viewport().get_visible_rect().size
	var tall := 2.0 * _far_now * tan(deg_to_rad(FOV) / 2.0)
	var off := _part_now.get_center() - Vector2(0.5, 0.5)
	h_offset = -off.x * tall * window.x / window.y * (1.0 - ease_now)
	v_offset = off.y * tall * (1.0 - ease_now)
