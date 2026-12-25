extends Node3D
## A stand-in for a fighter: one plain mesh on a small skeleton, posed by code. It stands on its
## origin and looks along -z. The finished characters (D-235) take its place later.

const Builder := preload("res://builder.gd")

enum {HIPS, SPINE, HEAD, ARM_L, FORE_L, ARM_R, FORE_R, THIGH_L, SHIN_L, THIGH_R, SHIN_R}
const BONES := [  # the bone it hangs from, and where its joint is
	[-1, Vector3(0, 0.92, 0)],
	[HIPS, Vector3(0, 1.08, 0)],
	[SPINE, Vector3(0, 1.5, 0)],
	[SPINE, Vector3(-0.23, 1.42, 0)],
	[ARM_L, Vector3(-0.23, 1.14, 0)],
	[SPINE, Vector3(0.23, 1.42, 0)],
	[ARM_R, Vector3(0.23, 1.14, 0)],
	[HIPS, Vector3(-0.1, 0.9, 0)],
	[THIGH_L, Vector3(-0.1, 0.48, 0)],
	[HIPS, Vector3(0.1, 0.9, 0)],
	[THIGH_R, Vector3(0.1, 0.48, 0)],
]
const SKIN := Color("c99b78")
const STEEL := Color("c4c8cc")
const PARTY := [Color("2f6f8f"), Color("3f8a86"), Color("4b6aa8"), Color("5a8f5f")]
const FOES := [Color("9c3b2e"), Color("8a4a2a"), Color("7d3550"), Color("a0582f")]

const BLOW := 0.35  ## Seconds from the wind-up to the hit: with the way to the server, 0.4 or so (issue #918).

var id := ""
var party := false
var square := ""
var lying := ""  ## How it lies: prone, down or dead; "" on its feet.
var wading := 0.0  ## How deep it stands in water. Whoever lies there floats.

var _doing := "idle"
var _since := 0.0  # seconds since it began doing that
var _pace := 1.0  # how much slower than usual a blow is
var _pose := PackedVector3Array()  # each bone's turn now
var _sunk := 0.0  # how far the hips have dropped
var _tilt := 0.0  # how far the body has gone over, in radians
var _heading := 0.0
var _clock := 0.0
var _body := Node3D.new()
var _bones := Skeleton3D.new()
var _paint: Material

static var _meshes := {}


func setup(seen: Dictionary, number: int) -> void:
	id = seen.id
	party = seen.party
	add_child(_body)
	_body.add_child(_bones)
	for bone in BONES.size():
		var up: int = BONES[bone][0]
		_bones.add_bone(str(bone))
		_bones.set_bone_parent(bone, up)
		var from: Vector3 = BONES[up][1] if up >= 0 else Vector3.ZERO
		_bones.set_bone_rest(bone, Transform3D(Basis(), BONES[bone][1] - from))
	_bones.reset_bone_poses()
	_pose.resize(BONES.size())
	var colours: Array = PARTY if party else FOES
	var skin := Skin.new()
	for bone in BONES.size():
		skin.add_bind(bone, _bones.get_bone_global_rest(bone).affine_inverse())
	var shape := MeshInstance3D.new()
	shape.mesh = _mesh(colours[number % colours.size()])
	shape.skin = skin
	_paint = Builder.paint().duplicate()
	if not Builder.before:
		_paint.set(&"shader_parameter/rim", 0.5)
	shape.material_override = _paint
	_bones.add_child(shape)
	shape.skeleton = NodePath("..")
	_clock = number * 0.37


static func _mesh(shirt: Color) -> ArrayMesh:
	if _meshes.has(shirt):
		return _meshes[shirt]
	var out := Builder.new()
	var trousers := shirt.darkened(0.45)
	var boots := Color("3a2a1e")
	out.ball(Vector3(0, 0.94, 0), Vector3(0.2, 0.16, 0.15), trousers, HIPS)
	out.post(Vector3(0, 0.98, 0), Vector3(0, 1.42, 0), 0.17, 0.21, shirt, SPINE)
	out.ball(Vector3(0, 1.42, 0), Vector3(0.24, 0.1, 0.16), shirt, SPINE)
	out.post(Vector3(0, 1.45, 0), Vector3(0, 1.58, 0), 0.06, 0.06, SKIN, HEAD)
	out.ball(Vector3(0, 1.68, 0), Vector3(0.12, 0.14, 0.13), SKIN, HEAD)
	out.ball(Vector3(0, 1.74, 0.02), Vector3(0.135, 0.1, 0.14), boots, HEAD)
	for hand: float in [-1.0, 1.0]:
		var arm := ARM_L if hand < 0 else ARM_R
		var leg := THIGH_L if hand < 0 else THIGH_R
		var x := 0.23 * hand
		out.post(Vector3(x, 1.14, 0), Vector3(x, 1.42, 0), 0.055, 0.075, shirt, arm)
		out.post(Vector3(x, 0.88, 0), Vector3(x, 1.14, 0), 0.04, 0.05, SKIN, arm + 1)
		out.ball(Vector3(x, 0.85, 0), Vector3(0.05, 0.06, 0.05), SKIN, arm + 1)
		x = 0.1 * hand
		out.post(Vector3(x, 0.48, 0), Vector3(x, 0.92, 0), 0.07, 0.1, trousers, leg)
		out.post(Vector3(x, 0.06, 0), Vector3(x, 0.48, 0), 0.055, 0.07, boots, leg + 1)
		out.box(Vector3(0.11, 0.08, 0.26), Vector3(x, 0.04, -0.06), boots, leg + 1)
	out.box(Vector3(0.14, 0.03, 0.03), Vector3(0.23, 0.85, -0.08), boots, FORE_R)
	out.box(Vector3(0.025, 0.06, 0.75), Vector3(0.23, 0.85, -0.45), STEEL, FORE_R)
	_meshes[shirt] = out.mesh(true)
	return _meshes[shirt]


# -- what it is told to do --------------------------------------------------------------------


func play(what: String, pace := 1.0) -> void:
	_doing = what
	_since = 0.0
	_pace = pace


## Lies down as told, or stands up again with "".
func lie(how: String) -> void:
	if how == lying:
		return
	lying = how
	play("idle")


func face(towards: Vector3) -> void:
	var way := towards - position
	if Vector2(way.x, way.z).length() > 0.05:
		_heading = atan2(-way.x, -way.z)


## Turns to a facing of the fight data: degrees clockwise from the top of the map.
func turn(facing: float) -> void:
	_heading = -deg_to_rad(facing)


## Everything as it should end up, with nothing left to move.
func still() -> void:
	_doing = "idle"
	rotation.y = _heading
	scale = Vector3.ONE
	_tilt = _lean()


func head() -> Vector3:
	return above(0.5 if lying in ["down", "dead"] else 1.95)


## A spot this high over its feet, which are under water when it wades.
func above(height: float) -> Vector3:
	return position + Vector3.UP * (height - (0.0 if lying else wading))


# -- posing -----------------------------------------------------------------------------------


func _lean() -> float:
	return {"prone": -PI / 2.0, "down": PI / 2.0, "dead": PI / 2.0}.get(lying, 0.0)


func _process(delta: float) -> void:
	_since += delta
	_clock += delta
	var ease_in := 1.0 - exp(-delta * 18.0)
	rotation.y = lerp_angle(rotation.y, _heading, ease_in)
	_tilt = lerpf(_tilt, _lean(), 1.0 - exp(-delta * 9.0))
	_body.rotation.x = _tilt
	# Lying, it is centred on its square and just above the ground.
	var over := absf(_tilt) / (PI / 2.0)
	_body.position = Vector3(0, 0.14 * over - wading * (1.0 - over), -0.85 * signf(_tilt) * over)
	_paint.set(&"albedo_color" if Builder.before else &"shader_parameter/tint", Color.WHITE.lerp(Color(0.55, 0.52, 0.5), over if lying == "dead" else 0.0))
	var wanted := _wanted()
	for bone in BONES.size():
		_pose[bone] = _pose[bone].lerp(wanted.get(bone, Vector3.ZERO), ease_in)
		_bones.set_bone_pose_rotation(bone, Quaternion.from_euler(_pose[bone]))
	var sink: float = wanted.get("sink", 0.0)
	_sunk = lerpf(_sunk, sink, ease_in)
	var rest: Vector3 = BONES[HIPS][1]
	_bones.set_bone_pose_position(HIPS, rest + Vector3(0, -_sunk, 0))


## The turn of each bone for what it does now. Turning about x swings a limb: forward is up
## to +PI/2 for an arm or a thigh.
func _wanted() -> Dictionary:
	if lying:
		return {ARM_L: Vector3(0, 0, -0.9), ARM_R: Vector3(0, 0, 0.7), THIGH_L: Vector3(0, 0, -0.2), THIGH_R: Vector3(0, 0, 0.15)}
	var now := _since / _pace
	match _doing:
		"walk":
			var swing := sin(_clock * 11.0)
			return {
				THIGH_L: Vector3(swing * 0.7, 0, 0), THIGH_R: Vector3(-swing * 0.7, 0, 0),
				SHIN_L: Vector3(-maxf(0.0, -swing) * 0.9, 0, 0), SHIN_R: Vector3(-maxf(0.0, swing) * 0.9, 0, 0),
				ARM_L: Vector3(-swing * 0.6, 0, -0.1), ARM_R: Vector3(swing * 0.4 + 0.2, 0, 0.1),
				FORE_L: Vector3(0.4, 0, 0), FORE_R: Vector3(0.6, 0, 0), SPINE: Vector3(-0.12, 0, 0),
			}
		"strike":
			if now < BLOW * 0.7:  # the arm goes up and back
				return {
					ARM_R: Vector3(2.7, 0, 0.3), FORE_R: Vector3(1.0, 0, 0), SPINE: Vector3(0.12, -0.5, 0),
					ARM_L: Vector3(0.6, 0, -0.3), THIGH_R: Vector3(-0.3, 0, 0), THIGH_L: Vector3(0.3, 0, 0),
				}
			if now < BLOW + 0.25:  # and down
				return {
					ARM_R: Vector3(0.7, 0, -0.2), FORE_R: Vector3(-0.35, 0, 0), SPINE: Vector3(-0.4, 0.45, 0),
					ARM_L: Vector3(-0.5, 0, -0.4), THIGH_L: Vector3(0.75, 0, 0), SHIN_L: Vector3(-0.6, 0, 0),
					THIGH_R: Vector3(-0.45, 0, 0), "sink": 0.1,
				}
		"shoot":
			if now < BLOW + 0.25:
				return {
					ARM_R: Vector3(1.5, 0, 0), FORE_R: Vector3(0.1, 0, 0), ARM_L: Vector3(1.4, -0.5, 0),
					FORE_L: Vector3(0.5, 0, 0), THIGH_L: Vector3(0.25, 0, 0), THIGH_R: Vector3(-0.25, 0, 0),
				}
		"flinch":
			if now < 0.3:
				return {
					SPINE: Vector3(0.5, 0.3, 0), HEAD: Vector3(0.3, 0, 0), ARM_L: Vector3(0.7, 0, -0.7),
					ARM_R: Vector3(0.3, 0, 0.7), THIGH_L: Vector3(0.4, 0, 0), SHIN_L: Vector3(-0.5, 0, 0), "sink": 0.08,
				}
		"dodge":
			if now < 0.35:
				return {
					SPINE: Vector3(0.25, 0, 0.45), HIPS: Vector3(0, 0, 0.15), ARM_L: Vector3(0.5, 0, -0.6),
					ARM_R: Vector3(1.2, 0, 0.4), THIGH_L: Vector3(0.3, 0, -0.3), SHIN_L: Vector3(-0.5, 0, 0), "sink": 0.12,
				}
	# On guard, breathing.
	var breath := sin(_clock * 2.2) * 0.03
	return {
		SPINE: Vector3(breath - 0.06, 0.12, 0), ARM_L: Vector3(0.35, 0, -0.18), FORE_L: Vector3(0.75, 0, 0),
		ARM_R: Vector3(0.45 + breath, 0, 0.12), FORE_R: Vector3(0.7, 0, 0), THIGH_L: Vector3(0.2, 0, -0.06),
		SHIN_L: Vector3(-0.2, 0, 0), THIGH_R: Vector3(-0.12, 0, 0.06), SHIN_R: Vector3(-0.12, 0, 0), "sink": 0.02,
	}
