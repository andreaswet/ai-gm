extends "res://shoot.gd"
## Films figures that act by themselves, the way the game plays them (actor.gd, pose.gd), on the plain stage of shoot.gd.
## godot --path <this folder> --fixed-fps 30 --rendering-driver opengl3 --script act.gd -- job.json      (see scripts/act_film.py)

const Actor := preload("res://actor.gd")

var cast: Array[Node3D] = []
var acting := 0  # figures that are not through yet
var worst := {}  # move: how far a foot on the ground slipped from one picture to the next, in metres
var _feet := {}


func _initialize() -> void:
	await process_frame  # nothing is in the tree before the first one
	var job: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0]))
	seed(int(job.get("seed", 1)))
	_stage(job)
	world.size = Vector2i(job.size[0], job.size[1])
	for a in job.actors:
		cast.append(_enter(a, job))
	var cam := Camera3D.new()
	world.add_child(cam)
	var c: Dictionary = job.camera
	cam.fov = c.get("fov", 24.0)
	var from := Vector3(0, 0, c.far).rotated(Vector3.RIGHT, -deg_to_rad(c.tilt)).rotated(Vector3.UP, deg_to_rad(c.yaw))
	cam.look_at_from_position(v3(c.look) + from, v3(c.look))
	await process_frame
	for i in cast.size():
		acting += 1
		_perform(cast[i], job.actors[i].acts)
	var n := 0
	var after := 0
	var played := {}
	while after < int(job.get("after", 20)) and n < int(job.get("most", 900)):
		await process_frame
		await RenderingServer.frame_post_draw
		if job.get("pictures", true):
			world.get_texture().get_image().save_jpg("%s/%05d.jpg" % [job.out, n], 0.93)
		if job.get("moves", false):
			for i in cast.size():
				if cast[i].move != played.get(i, ""):
					played[i] = cast[i].move
					print("MOVE %.2f s, figure %d: %s" % [n / 30.0, i, cast[i].move])
		n += 1
		after += int(acting == 0)
	print("SLIP ", JSON.stringify(worst))
	quit()


func _enter(a: Dictionary, job: Dictionary) -> Node3D:
	var figure := _load(a.path)
	Look.apply(figure, job.get("style", {}))
	var who := Actor.new()
	world.add_child(who)
	who.setup(figure, JSON.parse_string(FileAccess.get_file_as_string(a.report)))
	who.place(Vector3(a.at[0], 0, a.at[1]), deg_to_rad(a.get("yaw", 0.0)))
	for bone: String in a.get("held", {}):
		var hand := BoneAttachment3D.new()
		who.pose.bones().add_child(hand)
		hand.bone_name = bone
		var thing := _load(a.held[bone])
		Look.apply(thing, job.get("style", {}))
		hand.add_child(thing)
	who.pose.modification_processed.connect(_watch_feet.bind(who))
	return who


## One after the other: ["wait", seconds] ["go", [x, z], ...] ["run", [x, z], ...] ["ready", true] ["face", [x, z]]
## ["strike", number of the other, heavy, "hit" / "parry" / "die" / ""] ["look", number of the other, or -1]
func _perform(who: Node3D, acts: Array) -> void:
	for act: Array in acts:
		match act[0]:
			"wait":
				await create_timer(act[1]).timeout
			"go", "run":
				var way: Array[Vector3] = [who.position]
				for p: Array in act.slice(1):
					way.append(Vector3(p[0], 0, p[1]))
				await who.go(way, act[0] == "run")
			"ready":
				await who.stance(act[1])
			"face":
				await who.face(Vector3(act[1][0], 0, act[1][1]))
			"look":
				who.pose.watch = null if act[1] < 0 else cast[act[1]].position + Vector3.UP * 1.5
			"strike":
				await _strike(who, cast[act[1]], act[2], act[3])
	acting -= 1


func _strike(who: Node3D, other: Node3D, heavy: bool, end: String) -> void:
	await who.stance(true)
	await who.face(other.position)
	who.strike(other.position, heavy, end == "parry")
	if end != "":  # what the other one does begins so that both meet at the same moment
		await create_timer(float(who.facts["heavy_attack" if heavy else "attack"].hit) - float(other.facts[end].hit)).timeout
		var push: Vector3 = (other.position - who.position).normalized()
		if end == "parry":
			other.parry()
		elif end == "hit":
			other.struck(push * 0.12)
		else:
			other.fall(push * 0.12)
	await who.done


func _watch_feet(who: Node3D) -> void:
	var bones: Skeleton3D = who.pose.bones()
	for side: String in ["LeftToes", "RightToes"]:
		var at := (bones.global_transform * bones.get_bone_global_pose(bones.find_bone(side))).origin
		var key := [who, side]
		var low := bones.get_bone_global_rest(bones.find_bone(side)).origin.y + 0.008
		if _feet.has(key) and at.y < low and _feet[key].y < low:
			var slip := Vector2(at.x - _feet[key].x, at.z - _feet[key].z).length()
			worst[who.move] = maxf(worst.get(who.move, 0.0), snappedf(slip, 0.0001))
		_feet[key] = at
