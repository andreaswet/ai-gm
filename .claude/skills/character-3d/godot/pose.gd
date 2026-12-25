extends SkeletonModifier3D
## The last hand on a figure's pose, after the move and before it is drawn:
## 1. a new move takes over from whatever he was doing, without a jump (`begin`), and what hangs loose swings on;
## 2. head, neck and chest turn to what he watches (`watch`);
## 3. a foot on the ground stays where it is, whatever the body does, and stands on the ground there is;
## 4. a coat gives way to legs that are elsewhere than the move thinks.

const LEGS := ["Left", "Right"]
const PULL := 45.0  ## How cloth swings on after a move: the pull back to where it hangs, and what slows it down.
const DRAG := 9.0
const CLOSE := [0.18, 0.13]  ## Metres between the middle of a thigh or a shin and cloth. Closer only if the move itself has it closer.
const NEAR := 12.0  ## Metres from the camera. Farther away nobody sees a knee come through a coat.
const REACH := 0.997  ## How far a leg stretches, as a part of its length.

var ground := Callable()  ## (x, z) -> height. Without it the ground is as high as his feet.
var watch: Variant = null  ## A place in the world, or null.
var root_turn := 1.0  ## The turns on the spot are a quarter turn; this makes them more or less.
var whole_turn := 0.0  ## How far the move turns him by itself, in radians.
var stride := 1.0  ## How far he steps, compared to the move.
var left := -1.0  ## Metres that the move still brings him before he stands, if it is a last step: the feet come down where he will stand.
var come := 0.0  ## Metres that the move has brought him so far.
var loose := PackedStringArray()  ## Bones of coat, sash and hair.
var lying := 0.0  ## 1: he lies on the ground as a whole, and his feet no longer look for it.
var standing := true  ## He stands: a foot that is off its place steps back to it.

var _bones: Skeleton3D
var _seen := []  # each bone's turn as last shown, and the one before
var _hip := [Vector3.ZERO, Vector3.ZERO]
var _off := PackedVector3Array()  # what is left of the difference with the move before: turn, and speed of turning
var _speed := PackedVector3Array()
var _hip_off := Vector3.ZERO
var _hip_speed := Vector3.ZERO
var _left := 0.0
var _whole := 0.0
var _new := false
var _delta := 1.0 / 60.0
var _apart := 1.0 / 60.0  # seconds between the two poses in _seen
var _gaze := Vector2.ZERO
var _gaze_speed := Vector2.ZERO
var _feet := {}
var _sunk := 0.0
var _yet := 0.0  # what the figure still has to turn more than the move knows
var _sole := {}  # where the heel is, seen from the ankle, and how high the toes are when they stand
var _move := {}  # what the move itself does with each foot
var _id := {}
var _swings := {}
var _hems := []  # chains of cloth that hang beside the legs: bones, their far ends and the room that the move gives them
var _links := []  # all their links, one after the other
var _hips_were := Transform3D()
var _fresh := true  # nobody has seen him yet: cloth is at once where it belongs
var _knees: Array[Vector3] = []  # where the move has hips, knees and ankles


## The next move starts now. seconds: how long the last one keeps ringing through.
func begin(seconds: float) -> void:
	_new = true
	_whole = maxf(seconds, 0.001)


## Forget where the feet were: he has been put somewhere else.
func placed() -> void:
	_feet.clear()
	_fresh = true


## How far the body has got away from a foot that stands, in metres.
func strain() -> float:
	return _feet.values().reduce(func(most: float, f: Dictionary) -> float: return maxf(most, f.off.length()), 0.0)


func bones() -> Skeleton3D:
	return get_skeleton()


func _setup() -> void:
	_bones = get_skeleton()
	for b in _bones.get_bone_count():
		_id[_bones.get_bone_name(b)] = b
	_off.resize(_bones.get_bone_count())
	_speed.resize(_bones.get_bone_count())
	for called in loose:
		_swings[_id[called]] = true
	for called in loose:
		var b: int = _id[called]
		if _bones.get_bone_parent(b) != _id.Hips:
			continue
		var chain := []
		while b >= 0:
			var next := -1
			for c in _bones.get_bone_children(b):
				next = c if _swings.has(c) else next
			chain.append({"bone": b, "tip": _bones.get_bone_rest(next).origin if next >= 0 else _bones.get_bone_rest(b).origin, "legs": [], "meant": Transform3D(), "gives": Vector3.ZERO})
			b = next
		_hems.append(chain)
	for chain: Array in _hems:
		var x := _bones.get_bone_rest(chain[0].bone).origin.x
		for l: Dictionary in chain:
			l.legs = [0, 1, 2, 3] if absf(x) < 0.04 else [0, 1] if x > 0.0 else [2, 3]
		_links.append_array(chain)
	for s: String in LEGS:
		var rest := _bones.get_bone_global_rest(_id[s + "Foot"])
		_sole[s] = {"heel": rest.affine_inverse() * Vector3(rest.origin.x, 0.0, rest.origin.z - 0.055), "high": _bones.get_bone_global_rest(_id[s + "Toes"]).origin.y}
		_move[s] = {"at": [Vector3.ZERO, Vector3.ZERO], "yaw": 0.0, "turns": 0.0, "goes": [0.0, 0.0]}


func _process_modification_with_delta(delta: float) -> void:
	if _bones == null:
		_setup()
	_delta = maxf(delta, 0.0001)
	_steps_of_the_move()
	_knees = _joints()
	_hips_were = _bones.get_bone_global_pose(_id.Hips)
	for l: Dictionary in _links:
		l.meant = _bones.get_bone_pose(l.bone)
	_yet = 0.0
	if root_turn != 1.0:
		var q := _bones.get_bone_pose_rotation(_id.Root)
		var yaw := 2.0 * atan2(q.y, q.w)
		_yet = (root_turn - 1.0) * (whole_turn - yaw)
		_bones.set_bone_pose_rotation(_id.Root, Quaternion(Vector3.UP, yaw * root_turn))
	_take_over()
	_look()
	_stand()
	_give_way()


# -- one move after another -------------------------------------------------------------------


func _take_over() -> void:
	var n := _bones.get_bone_count()
	if _new and _seen.size() == 2:
		for b in n:
			var now := _bones.get_bone_pose_rotation(b)
			_off[b] = _turn_of(_seen[0][b] * now.inverse())
			_speed[b] = _turn_of(_seen[0][b] * _seen[1][b].inverse()) / _apart
		_off[_id.Root] = Vector3.ZERO
		_speed[_id.Root] = Vector3.ZERO
		_hip_off = _hip[0] - _bones.get_bone_pose_position(_id.Hips)
		_hip_speed = (_hip[0] - _hip[1]) / _apart
		_left = _whole
	_new = false
	if _left > 0.0:
		_left = maxf(_left - _delta, 0.0)
		var u := 1.0 - _left / _whole
		var u3 := u * u * u
		var rest := 1.0 - 10.0 * u3 + 15.0 * u3 * u - 6.0 * u3 * u * u
		var ahead := (u - 6.0 * u3 + 8.0 * u3 * u - 3.0 * u3 * u * u) * minf(_whole, 0.25)
		for b in n:
			if _swings.has(b):
				continue
			var r := _off[b] * rest + _speed[b] * ahead
			var a := r.length()
			if a > 0.0005:
				_bones.set_bone_pose_rotation(b, Quaternion(r / a, a) * _bones.get_bone_pose_rotation(b))
		_bones.set_bone_pose_position(_id.Hips, _bones.get_bone_pose_position(_id.Hips) + _hip_off * rest + _hip_speed * ahead)
	var part := minf(_delta, 0.05)
	for b: int in _swings:
		_speed[b] = (_speed[b] - _off[b] * PULL * part) / (1.0 + DRAG * part)
		_off[b] += _speed[b] * part
		var a := _off[b].length()
		if a > 0.002:
			_bones.set_bone_pose_rotation(b, Quaternion(_off[b] / a, a) * _bones.get_bone_pose_rotation(b))
	var shown: Array[Quaternion] = []
	shown.resize(n)
	for b in n:
		shown[b] = _bones.get_bone_pose_rotation(b)
	if _delta > 0.001 or _seen.is_empty():
		_seen = [shown, _seen[0] if _seen.size() else shown]
		_hip = [_bones.get_bone_pose_position(_id.Hips), _hip[0]]
		_apart = _delta
	else:  # Godot sometimes asks twice for the same moment
		_seen[0] = shown
		_hip[0] = _bones.get_bone_pose_position(_id.Hips)


static func _turn_of(q: Quaternion) -> Vector3:
	if q.w < 0.0:
		q = -q
	var s := Vector3(q.x, q.y, q.z)
	var l := s.length()
	return Vector3.ZERO if l < 1e-6 else s / l * 2.0 * atan2(l, q.w)


# -- where he looks -----------------------------------------------------------------------------


func _look() -> void:
	var goal := Vector2.ZERO
	var head: int = _id.Head
	if watch != null:
		var here := _bones.global_transform.affine_inverse() * (watch as Vector3) - _bones.get_bone_global_pose(head).origin
		var root := _bones.get_bone_pose_rotation(_id.Root)
		here = root.inverse() * here
		var yaw := atan2(here.x, here.z)
		if absf(yaw) < 2.4:
			goal = Vector2(clampf(yaw, -1.2, 1.2), clampf(-atan2(here.y, Vector2(here.x, here.z).length()), -0.35, 0.5))
	# like a spring that doesn't swing past
	_gaze_speed += ((goal - _gaze) * 60.0 - _gaze_speed * 15.0) * minf(_delta, 0.03)
	_gaze += _gaze_speed * minf(_delta, 0.03)
	if _gaze.length() < 0.003:
		return
	var up := (_bones.get_bone_global_pose(_id.Root).basis * Vector3.UP).normalized()
	for part: Array in [["UpperChest", 0.2, 0.0], ["Neck", 0.35, 0.3], ["Head", 0.45, 0.7]]:
		var b: int = _id[part[0]]
		var g := _bones.get_bone_global_pose(b)
		var side := Vector3.UP.cross(g.basis.z).normalized() if absf(g.basis.z.normalized().y) < 0.95 else Vector3.RIGHT
		g.basis = Basis(up, _gaze.x * part[1]) * Basis(side, _gaze.y * part[2]) * g.basis
		_bones.set_bone_global_pose(b, g)


## Before anything is added: does the move carry a foot along, and does it turn it, on its heel or its ball?
func _steps_of_the_move() -> void:
	for s: String in LEGS:
		var m: Dictionary = _move[s]
		var foot := _bones.get_bone_global_pose(_id[s + "Foot"])
		var at := [foot * (_sole[s].heel as Vector3), _bones.get_bone_global_pose(_id[s + "Toes"]).origin]
		var yaw := atan2(at[1].x - at[0].x, at[1].z - at[0].z)
		m.turns = 0.0 if _new else angle_difference(m.yaw, yaw)
		m.yaw = yaw
		for i in 2:
			at[i] = (at[i] as Vector3) * Vector3(1, 0, 1) * _bones.global_basis.get_scale().y + Vector3.BACK * come
			m.goes[i] = 0.0 if _new else (at[i] - m.at[i]).length() / _delta
		m.at = at


# -- feet on the ground ---------------------------------------------------------------------------


func _stand() -> void:
	var world := _bones.global_transform
	var home := world.affine_inverse()
	var base := world.origin
	var ahead: Vector3 = (world.basis * (_bones.get_bone_pose_rotation(_id.Root) * Vector3.BACK)).normalized()  # he looks along +z
	var goals := {}
	var low := 0.0
	for s: String in LEGS:
		var foot := world * _bones.get_bone_global_pose(_id[s + "Foot"])
		var toes := world * _bones.get_bone_global_pose(_id[s + "Toes"]).origin
		var f: Dictionary = _feet.get(s, {})
		if f.is_empty():
			f = {"off": Vector3.ZERO, "spin": 0.0, "was": [], "goes": Vector3.ZERO, "p": 1, "step": -1.0, "ground": 0.0}
			_feet[s] = f
		var heel: Vector3 = foot * (_sole[s].heel as Vector3)
		var way := toes - heel
		var points := [heel, toes]
		var high := [heel.y - base.y, toes.y - base.y - float(_sole[s].high) * world.basis.get_scale().y]
		var p := 0 if high[0] < high[1] else 1
		if p != f.p:  # he rolls from the heel to the toes: the foot turns round another point from now on
			var gap: Vector3 = points[f.p] - points[p]
			f.off += (gap - gap.rotated(Vector3.UP, f.spin)) * Vector3(1, 0, 1)
			f.p = p
		var on: bool = high[p] < 0.02 and _move[s].goes[p] < 0.25  # low, and the move doesn't carry it on
		var rel: float = (foot.origin - base).dot(ahead)
		var wish: Vector3 = ahead * (rel if left < 0.0 else left) * (stride - 1.0)
		if on:
			f.goes = Vector3.ZERO
		if on and f.was.size():
			var was: Array = f.was
			f.off -= (points[p] - was[p]) * Vector3(1, 0, 1)
			var before := was[2] as Vector3
			f.spin -= Vector2(before.z, before.x).angle_to(Vector2(way.z, way.x)) - float(_move[s].turns) if Vector2(way.x, way.z).length() > 0.05 else 0.0
			if standing and whole_turn == 0.0 and f.step < 0.0 and (f.off.length() > 0.05 or absf(f.spin) > 0.2) and _feet.values().all(func(o: Dictionary) -> bool: return o.step < 0.0):
				f.step = 0.0
		elif not on:
			var fade := exp(-_delta * 11.0)
			var ease := exp(-_delta * 18.0)
			var out: Vector3 = points[p] - base
			wish += out.rotated(Vector3.UP, _yet) - out  # it comes down where he will stand after the turn
			var from: Vector3 = f.off - wish  # it gets under way and comes to rest gently, also when the next move wants it elsewhere
			var part: Vector3 = (f.goes + from * 18.0) * _delta
			f.goes = (f.goes - part * 18.0) * ease
			f.off = wish + (from + part) * ease
			f.spin = _yet + (f.spin - _yet) * fade
		f.off = f.off.limit_length(0.30)
		f.spin = clampf(f.spin, -1.0, 1.0)
		var lift := 0.0
		if f.step >= 0.0:  # a small step back to where the foot belongs
			var before_ := smoothstep(0.1, 1.0, f.step)
			f.step += _delta / 0.24
			var gone := (smoothstep(0.1, 1.0, f.step) - before_) / maxf(1.0 - before_, 0.001)
			f.off *= 1.0 - gone
			f.spin *= 1.0 - gone
			lift = 0.05 * pow(sin(PI * clampf(f.step, 0.0, 1.0)), 0.7)
			if f.step >= 1.0:
				f.step = -1.0
		f.was = [heel, toes, way]
		var goal := foot
		if absf(f.spin) > 0.001:
			var pivot: Vector3 = points[p]
			goal = Transform3D(Basis(Vector3.UP, f.spin), Vector3.ZERO) * Transform3D(foot.basis, foot.origin - pivot)
			goal.origin += pivot
		goal.origin += f.off + Vector3.UP * lift
		if ground.is_valid():
			var there: float = float(ground.call(goal.origin.x, goal.origin.z)) - base.y
			there = clampf(there, -0.35, 0.45) * (1.0 - lying)
			f.ground = lerpf(f.ground, there, 1.0 - exp(-_delta * 18.0))
			goal.origin.y += f.ground
			low = minf(low, f.ground)
		goals[s] = home * goal
	# he sinks as far as the lower foot needs
	var hips := _bones.get_bone_global_pose(_id.Hips)
	var need := low * 0.6
	for s: String in LEGS:
		var a := _bones.get_bone_global_pose(_id[s + "UpperLeg"]).origin
		var most := REACH * (_bones.get_bone_global_pose(_id[s + "LowerLeg"]).origin.distance_to(a) + _bones.get_bone_global_pose(_id[s + "LowerLeg"]).origin.distance_to(_bones.get_bone_global_pose(_id[s + "Foot"]).origin))
		var d: Vector3 = goals[s].origin - a
		var flat := Vector2(d.x, d.z).length()
		if flat < most:
			need = minf(need, d.y + sqrt(most * most - flat * flat))
	_sunk = lerpf(_sunk, clampf(need, -0.25, 0.0), 1.0 - exp(-_delta * 20.0))
	if _sunk < -0.0005:
		hips.origin.y += _sunk
		_bones.set_bone_global_pose(_id.Hips, hips)
	for s: String in LEGS:
		_leg(s, goals[s])


# -- cloth beside the legs --------------------------------------------------------------------------


func _joints() -> Array[Vector3]:
	var at: Array[Vector3] = []
	for s: String in LEGS:
		for part: String in ["UpperLeg", "LowerLeg", "Foot"]:
			at.append(_bones.get_bone_global_pose(_id[s + part]).origin)
	return at


## From the leg to this place, the shortest way. which: left thigh, left shin, right thigh, right shin.
static func _from_leg(at: Array[Vector3], which: int, place: Vector3) -> Vector3:
	var a := at[which + int(which > 1)]
	var along := at[which + int(which > 1) + 1] - a
	return place - a - along * clampf((place - a).dot(along) / along.length_squared(), 0.0, 1.0)


func _give_way() -> void:
	var camera := _bones.get_viewport().get_camera_3d()
	if _hems.is_empty() or (camera and camera.global_position.distance_squared_to(_bones.global_position) > NEAR * NEAR):
		return
	var now := _joints()
	var same := true
	for i in 6:
		same = same and now[i].distance_squared_to(_knees[i]) < 0.00001
	var hips := _bones.get_bone_global_pose(_id.Hips)
	for chain: Array in _hems:
		if same and _off[chain[0].bone].length_squared() < 0.0001:
			for l: Dictionary in chain:
				l.gives = Vector3.ZERO
			continue
		var meant := _hips_were
		var above := hips
		for l: Dictionary in chain:
			var tip: Vector3 = l.tip
			meant *= l.meant as Transform3D
			var meant_arm := meant.basis * tip
			var own := _bones.get_bone_pose(l.bone)
			var g := above * own
			var arm := g.basis * tip
			var push := Vector3.ZERO
			for i: int in l.legs:
				for part: float in [0.5, 1.0]:
					var gap := _from_leg(now, i, g.origin + arm * part)
					var far := gap.length()
					var room := _from_leg(_knees, i, meant.origin + meant_arm * part).length()
					var close: float = CLOSE[i % 2]
					if room > close:  # what lies on top stays on top
						room = lerpf(close, room, 0.25)
					if far < room:
						push += gap * ((room - far) / maxf(far, 0.001) / part)
			l.gives = (l.gives as Vector3).lerp(push.limit_length(arm.length() * 0.45), 1.0 if _fresh else 1.0 - exp(-_delta * 20.0))  # cloth is moved, it doesn't jump
			push = l.gives
			if push.length_squared() > 0.000001:
				var turn := Basis(Quaternion(arm.normalized(), (arm + push).normalized()))
				g.basis = turn * g.basis
				_bones.set_bone_pose_rotation(l.bone, (above.basis.inverse() * g.basis).get_rotation_quaternion())
			above = g
	_fresh = false


func _leg(s: String, goal: Transform3D) -> void:
	var up := _bones.get_bone_global_pose(_id[s + "UpperLeg"])
	var low := _bones.get_bone_global_pose(_id[s + "LowerLeg"])
	var foot := _bones.get_bone_global_pose(_id[s + "Foot"])
	if foot.origin.distance_to(goal.origin) < 0.0005 and foot.basis.is_equal_approx(goal.basis):
		return
	var a := up.origin
	var ab := low.origin - a
	var bc := foot.origin - low.origin
	var ac := foot.origin - a
	var l1 := ab.length()
	var l2 := bc.length()
	var d := goal.origin - a
	var far := clampf(d.length(), absf(l1 - l2) + 0.01, (l1 + l2) * 0.9995)
	d = d.normalized() * far
	var n := ab.cross(ac)
	n = n.normalized() if n.length() > 1e-5 else (up.basis.x.normalized() * -1.0)
	var aim := Quaternion(ac.normalized(), d.normalized())
	n = aim * n
	var has := ab.angle_to(ac)
	var wants := acos(clampf((l1 * l1 + far * far - l2 * l2) / (2.0 * l1 * far), -1.0, 1.0))
	var thigh := Quaternion(n, has - wants) * aim
	var knee := a + thigh * ab
	var shin := Quaternion((thigh * bc).normalized(), (a + d - knee).normalized()) * thigh
	_bones.set_bone_global_pose(_id[s + "UpperLeg"], Transform3D(Basis(thigh) * up.basis, a))
	_bones.set_bone_global_pose(_id[s + "LowerLeg"], Transform3D(Basis(shin) * low.basis, knee))
	_bones.set_bone_global_pose(_id[s + "Foot"], Transform3D(goal.basis, a + d))
