extends Node3D
## A finished figure that acts: it goes along a path, turns, fights, takes a blow and falls. It stands on its origin and
## looks along +z. `facts` is the figure's report (captain.json, "moves"): how long a move is, how far it travels, when it hits.

signal landed  ## The blow of the move that is playing lands now.
signal done  ## The move that was playing is over.

const Pose := preload("res://pose.gd")
const BLEND := {"hit": 0.07, "die": 0.10, "attack": 0.10, "heavy_attack": 0.14, "parry": 0.06}  ## Seconds; anything else takes 0.2.

var facts := {}
var pose: SkeletonModifier3D
var ground := Callable():
	set(value):
		ground = value
		pose.ground = value

var move := ""
var fighting := false  ## Blade in front of him; otherwise it rests on his shoulder.
var fallen := false

var _anim: AnimationPlayer
var _at := 0.0  # seconds into the move
var _rate := 1.0
var _frozen := 0.0
var _hit_told := true
var _way: Curve3D  # the path he follows, flat
var _gone := 0.0  # metres along it
var _stride := 1.0
var _loop := {}  # while he walks: how many half turns of the loop, and how fast at both ends
var _busy := false  # he is working out this picture himself
var _shove := Vector3.ZERO  # how far he still has to give way
var _given := Vector3.ZERO  # how far a blow has driven him from his place
var _heading := 0.0
var _spin := 0.0  # how fast he comes round to it
var _turning := false  # he is in the middle of a turn on the spot
var _share := 1.0  # and this is how much of it he needs
var _pastimes: Array[String] = []  # what he does now and then while he stands at ease with nothing to look at
var _until := 0.0  # when he will
var _enough := INF  # seconds of this move that are enough
var _begun := 0  # how many moves he has begun


## model: his figure. report: what its maker wrote down about it, with his moves and the bones that hang loose.
func setup(model: Node3D, report: Dictionary) -> void:
	facts = report.moves
	add_child(model)
	_anim = model.find_children("*", "AnimationPlayer", true, false)[0]
	_anim.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	for clip: String in facts:
		if clip.begins_with("idle_") and not clip.contains("turn"):
			_pastimes.append(clip)
		if facts[clip].loop:
			_anim.get_animation(clip).loop_mode = Animation.LOOP_LINEAR
	var bones: Skeleton3D = model.find_children("*", "Skeleton3D", true, false)[0]
	pose = Pose.new()
	pose.loose = PackedStringArray(report.get("loose", []))
	bones.add_child(pose)
	_until = randf_range(0.5, 2.5) * float(facts.idle.seconds)
	_begin("idle", 0.0, minf(randf() * float(facts.idle.seconds), _until * 0.9))


## Puts him somewhere at once.
func place(where: Vector3, heading: float) -> void:
	position = where
	_heading = heading
	rotation.y = heading
	_spin = 0.0
	pose.placed()


# -- what he can do. Each of these can be awaited; the first three tell whether nothing came between --------


## Along these places, the first one being where he stands. In a fight he runs, otherwise he walks.
func go(spots: Array[Vector3], run := fighting) -> bool:
	if fallen or spots.size() < 2:
		return false
	_halt()
	var way := _rounded(spots)
	var ahead := way.sample_baked(0.35)
	if run != fighting and not await stance(run, run):  # the blade is still on its way when the first foot leaves
		return false
	if absf(_away(ahead)) > 0.5 and not await face(ahead):
		return false
	var gait := "run" if run else "walk"
	var plan := _plan(way.get_baked_length(), gait)
	_way = way
	_given = Vector3.ZERO
	_gone = 0.0
	_stride = plan.stride
	pose.stride = _stride
	pose.standing = false
	var through := await _play(plan.first, 0.3 if move == "draw" else -1.0)
	if through and plan.halves > 0:
		_loop = {"halves": plan.halves, "from": facts[plan.first].pace, "to": facts[plan.last].pace, "start": 0.5 if plan.first.ends_with("_left") else 0.0}
		through = await _play(gait, 0.0, _loop.start * float(facts[gait].seconds))
	if through:
		_loop = {}
		through = await _play(plan.last, 0.0)
	if through:
		_halt()
		_stand()
	return through


## Turns to a place: a little he does where he stands, more he does with steps.
func face(place_: Vector3) -> bool:
	if fallen:
		return false
	var by := _away(place_)
	if absf(by) < 0.12:
		_heading = rotation.y + by
		return true
	_halt()
	while absf(by) > 0.05:
		var part := clampf(by, -PI * 0.6, PI * 0.6)
		var clip := ("" if fighting else "idle_") + ("turn_left" if part > 0.0 else "turn_right")
		_share = absf(part) / absf(deg_to_rad(float(facts[clip].turns)))
		_heading = rotation.y + part
		if not await _play(clip):
			return false
		by -= part
		_stand(0.0)
	return true


## soon: enough when he stands on both feet, because he goes on at once.
func stance(ready_: bool, soon := false) -> bool:
	if ready_ == fighting or fallen:
		return not fallen
	_halt()
	fighting = ready_
	if soon:
		return await _play("draw", -1.0, 0.0, 0.66)
	var through := await _play("draw" if ready_ else "rest")
	if through:
		_stand()
	return through


## A cut at somebody, or at the air. Emits `landed` when the blade is there. parried: the other one's blade will be in the way.
func strike(at: Vector3, heavy := false, parried := false) -> void:
	if fallen:
		return
	_halt()
	if await stance(true) and await face(at):
		if await _play(blow(heavy, parried)):
			_stand()


## The move that such a cut plays. Not everyone has them all: nobody strikes a heavy blow with a two-handed weapon yet.
func blow(heavy := false, parried := false) -> String:
	for what: String in (["attack_parried"] if parried else []) + (["heavy_attack"] if heavy else []):
		if facts.has(what):
			return what
	return "attack"


## The other one's blade misses: he turns it aside. Call it so that `hit` of this move falls together with the blow.
func parry() -> void:
	_halt()
	if await _play("parry"):
		_stand()


## push: how far the blow drives him, in the world. His feet have to catch up.
func struck(push := Vector3.ZERO) -> void:
	_halt()
	fighting = true
	_shove = push
	if await _play("hit"):
		_stand()


func fall(push := Vector3.ZERO) -> void:
	_halt()
	fallen = true
	_shove = push
	pose.watch = null
	await _play("die")


## Holds everything for a moment, as when steel meets something hard.
func freeze(seconds: float) -> void:
	_frozen = maxf(_frozen, seconds)


# -- playing ------------------------------------------------------------------------------------------


func _stand(blend := 0.2) -> void:
	_begin("guard" if fighting else "idle", blend, 0.0)


## Whether he got through it: false if something else came between.
func _play(what: String, blend := -1.0, from := 0.0, until := INF) -> bool:
	_begin(what, BLEND.get(what, 0.2) if blend < 0.0 else blend, from, until)
	var mine := _begun
	while true:
		await done
		if _begun != mine:
			return false
		if _at >= _end():
			return true
	return false


func _begin(what: String, blend: float, from: float, until := INF) -> void:
	var before := move
	if _turning:  # what he has turned so far he keeps
		var q: Quaternion = pose.bones().get_bone_pose_rotation(pose.bones().find_bone("Root"))
		rotation.y += 2.0 * atan2(q.y, q.w) * float(pose.root_turn)
	move = what
	_begun += 1
	_turning = facts[what].get("turns", 0) != 0
	pose.root_turn = _share if _turning else 1.0
	pose.whole_turn = deg_to_rad(float(facts[what].get("turns", 0)))
	_at = from
	_enough = until
	_hit_told = facts[what].get("hit") == null
	pose.bones().reset_bone_poses()  # a move has no tracks for bones that it leaves alone
	_anim.play(what)
	_anim.seek(from, true)
	pose.come = _come(what, from)
	if before != "":
		pose.begin(blend)
	if not _busy:  # a timer calls when the bones of this picture are done already: without this he shows the old pose, turned by the new move
		pose.bones().notification(Skeleton3D.NOTIFICATION_UPDATE_SKELETON)


## No longer on his way anywhere.
func _halt() -> void:
	_way = null
	_loop = {}
	_stride = 1.0
	pose.stride = 1.0
	pose.left = -1.0
	pose.standing = true


func _away(place_: Vector3) -> float:
	return angle_difference(rotation.y, atan2(place_.x - position.x, place_.z - position.z))


func _end() -> float:
	var whole := float(facts[move].seconds)
	if _loop:
		return (_loop.start + _loop.halves * 0.5) * whole
	if move == "idle" and _pastimes and pose.watch == null:
		return maxf(_until, _at)
	return INF if facts[move].loop else minf(whole, _enough)


## How far the move has brought him after this many seconds, in metres.
func _come(what: String, at: float) -> float:
	var f: Dictionary = facts[what]
	if f.has("travel"):
		var x := clampf(at * 30.0, 0.0, f.travel.size() - 1.0)
		var i := mini(int(x), f.travel.size() - 2)
		return lerpf(f.travel[i], f.travel[i + 1], x - i)
	return at * float(f.metres_per_second)


func _process(delta: float) -> void:
	if move == "":
		return
	if _frozen > 0.0:
		_frozen -= delta
		_anim.advance(0.0)
		return
	var left := delta
	_busy = true
	while left > 0.0:
		_rate = _pace()
		var room := (_end() - _at) / _rate
		var step := minf(left, room)
		var before := _come(move, _at)
		_at += step * _rate
		if _way:
			_gone += (_come(move, _at) - before) * _stride
			pose.left = _come(move, INF) - _come(move, _at) if move.contains("_stop") else -1.0
		pose.come = _come(move, _at)
		_anim.advance(step * _rate)
		left -= step
		if not _hit_told and _at >= float(facts[move].hit):
			_hit_told = true
			landed.emit()
		if step < room:
			break
		var was := move
		if was in _pastimes or was == "idle":
			if was == "idle":  # another one each time
				_pastimes.push_back(_pastimes.pop_at(randi() % maxi(_pastimes.size() - 1, 1)))
			_begin("idle" if was != "idle" else _pastimes[-1], 0.35, 0.0)
			_until = randi_range(1, 3) * float(facts.idle.seconds)
			continue
		done.emit()  # whoever waits begins the next move at once, and the rest of this moment goes to it
		if move == was and _at >= _end():
			break
	_busy = false
	if _way:
		_follow(delta)
	elif fallen and _at >= float(facts[move].get("falls", [INF])[0]):
		_lie(clampf(inverse_lerp(facts[move].falls[0], facts[move].falls[1], _at), 0.0, 1.0))
	else:
		_come_round(delta, 7.0)
		var part := Vector3.ZERO
		if _shove != Vector3.ZERO and _at > float(facts[move].hit if facts[move].get("hit") else 0.0):
			part = _shove * (1.0 - exp(-delta * 7.0)) * clampf(1.2 - pose.strain() / 0.2, 0.0, 1.0)  # his feet have to come along
			_shove = Vector3.ZERO if _shove.length() < 0.005 else _shove - part
		elif move == "hit" and _given != Vector3.ZERO:  # he steps up again, to the place where he stood
			var now := _at / float(facts.hit.seconds)
			var was := smoothstep(0.62, 0.80, now - delta / float(facts.hit.seconds))
			part = -_given * (1.0 if was > 0.99 else (smoothstep(0.62, 0.80, now) - was) / (1.0 - was))
		if part != Vector3.ZERO:
			_given += part
			position += part
			if ground.is_valid():
				position.y = float(ground.call(position.x, position.z))


func _pace() -> float:
	if _loop.is_empty():
		return 1.0
	var x := _turns()
	return minf(1.0, minf(lerpf(_loop.from, 1.0, clampf(x, 0.0, 1.0)), lerpf(_loop.to, 1.0, clampf(_loop.halves - x, 0.0, 1.0))))


## Half turns of the loop so far.
func _turns() -> float:
	return _at / float(facts[move].seconds) * 2.0 - float(_loop.start) * 2.0


func _come_round(delta: float, quick: float) -> void:
	if _turning:
		return
	var dt := minf(delta, 0.05)
	_spin += (angle_difference(rotation.y, _heading) * quick * quick - _spin * 2.0 * quick) * dt
	rotation.y += _spin * dt


## Down on the ground, whichever way it slopes. part: 0 he still stands, 1 he lies.
func _lie(part: float) -> void:
	pose.lying = part * part * (3.0 - 2.0 * part)
	if not ground.is_valid():
		return
	var high := func(ahead: float, left: float) -> float:
		var p := position + Vector3(left, 0.0, ahead).rotated(Vector3.UP, _heading)
		return ground.call(p.x, p.z)
	var front: float = high.call(0.9, 0.0)
	var back: float = high.call(-0.5, 0.0)
	var up := Vector3((high.call(0.3, -0.4) - high.call(0.3, 0.4)) / 0.8, 1.0, (back - front) / 1.4).normalized()  # square to the ground under him
	basis = Basis(Vector3.UP, _heading) * Basis(Quaternion.IDENTITY.slerp(Quaternion(Vector3.UP, up), pose.lying))
	position.y = lerpf(ground.call(position.x, position.z), lerpf(back, front, 0.5 / 1.4), pose.lying)


func _follow(delta: float) -> void:
	var whole := _way.get_baked_length()
	var here := _way.sample_baked(clampf(_gone, 0.0, whole))
	position.x = here.x
	position.z = here.z
	if ground.is_valid():
		position.y = lerpf(position.y, float(ground.call(here.x, here.z)), 1.0 - exp(-delta * 12.0))
	var ahead := _way.sample_baked(minf(_gone + 0.30, whole)) - _way.sample_baked(maxf(minf(_gone + 0.30, whole) - 0.35, 0.0))
	if ahead.length() > 0.02:
		_heading = atan2(ahead.x, ahead.z)
	_come_round(delta, 11.0)


# -- the way there ---------------------------------------------------------------------------------------


## The way with its corners rounded off.
func _rounded(spots: Array[Vector3]) -> Curve3D:
	var c := Curve3D.new()
	c.bake_interval = 0.05
	for i in spots.size():
		var p := spots[i] * Vector3(1, 0, 1)
		if i == 0 or i == spots.size() - 1:
			c.add_point(p)
			continue
		var a := (spots[i - 1] * Vector3(1, 0, 1) - p)
		var b := (spots[i + 1] * Vector3(1, 0, 1) - p)
		if a.normalized().dot(b.normalized()) < -0.98:
			continue
		var r := minf(0.6, minf(a.length(), b.length()) * 0.45)
		c.add_point(p + a.normalized() * r, Vector3.ZERO, -a.normalized() * r * 0.55)
		c.add_point(p + b.normalized() * r, -b.normalized() * r * 0.55, Vector3.ZERO)
	return c


## Which first step, how many half turns of the walk and which last step come closest to this distance.
func _plan(distance: float, gait: String) -> Dictionary:
	var best := {}
	var half := float(facts[gait].metres_per_second) * float(facts[gait].seconds) * 0.5
	for first: String in facts:
		if not first.begins_with(gait + "_start"):
			continue
		for last: String in facts:
			if not last.begins_with(gait + "_stop"):
				continue
			var odd := 1 if first.ends_with("_left") != last.ends_with("_left") else 0
			for halves in range(odd, 200, 2):
				var far := float(facts[first].travel[-1]) + float(facts[last].travel[-1]) + halves * half
				var off := absf(log(distance / far))
				if best.is_empty() or off < best.off:
					best = {"first": first, "last": last, "halves": halves, "stride": distance / far, "off": off}
				if far > distance * 1.6:
					break
	return best
