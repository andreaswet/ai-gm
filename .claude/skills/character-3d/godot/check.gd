extends SceneTree
## Opens characters the way the game would, from an imported project, and reports what Godot made of them.
## Run by scripts/godot_check.py.

const HUMANOID := ["Hips", "Spine", "Chest", "UpperChest", "Neck", "Head", "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand", "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "LeftToes", "RightUpperLeg", "RightLowerLeg", "RightFoot", "RightToes"]


func _initialize() -> void:
	var out := {}
	var names: PackedStringArray = OS.get_cmdline_user_args()
	var scenes := []
	for n in names:
		var ps: PackedScene = load("res://%s.glb" % n)
		var s := ps.instantiate()
		scenes.append(ps)
		var sk: Skeleton3D = s.find_child("Skeleton3D", true, false)
		var ap: AnimationPlayer = s.find_child("AnimationPlayer", true, false)
		var missing := []
		for b in HUMANOID:
			if sk.find_bone(b) < 0:
				missing.append(b)
		var mesh: MeshInstance3D = s.find_children("*", "MeshInstance3D", true, false)[0]
		var loops := []
		var sets := {}  # what each move sets: bones and face shapes
		var all := {}
		for a in ap.get_animation_list():
			var move := ap.get_animation(a)
			if move.loop_mode != Animation.LOOP_NONE:
				loops.append(a)
			sets[a] = range(move.get_track_count()).map(func(i): return "%s %d" % [move.track_get_path(i), move.track_get_type(i)])
			for x in sets[a]:
				all[x] = true
		var keeps := {}  # what a move leaves as the move before it had it
		for a in sets:
			var lacks := all.keys().filter(func(x): return x not in sets[a])
			if lacks:
				keeps[a] = lacks
		var parts := []  # triangles near to far, for each material
		for k in mesh.mesh.get_surface_count():
			var data := RenderingServer.mesh_get_surface(mesh.mesh.get_rid(), k)
			var steps := [data["index_count"] / 3]
			for l in data.get("lods", []):
				steps.append(l["index_data"].size() / (6 if data["vertex_count"] < 65536 else 12))
			parts.append(steps)
		var levels := []
		for i in parts.map(func(x): return x.size()).max():
			levels.append(parts.reduce(func(sum, x): return sum + x[min(i, x.size() - 1)], 0))
		out[n] = {"bones": sk.get_bone_count(), "missing": missing, "moves": ap.get_animation_list(), "loops": loops, "keeps": keeps, "looks": all.keys().filter(func(x): return x.ends_with(" %d" % Animation.TYPE_BLEND_SHAPE)).size(), "meshes": s.find_children("*", "MeshInstance3D", true, false).size(), "surfaces": mesh.mesh.get_surface_count(), "face_shapes": mesh.mesh.get_blend_shape_count(), "grips": s.find_child("RightHeld", true, false) != null and s.find_child("LeftHeld", true, false) != null, "capsule": [s.get_node("Body/Shape").shape.radius, s.get_node("Body/Shape").shape.height], "levels": levels, "texture": mesh.get_surface_override_material(0).get_shader_parameter("colour_map").get_class()}
		s.free()
	# a full fight: twenty figures, each playing its own move, seen by the fight camera
	var world := Node3D.new()
	root.add_child(world)
	root.size = Vector2i(1280, 720)
	var sun := DirectionalLight3D.new()
	world.add_child(sun)
	sun.look_at_from_position(Vector3(-2.2, 3.4, 3), Vector3.ZERO)
	sun.shadow_enabled = true
	var cam := Camera3D.new()
	world.add_child(cam)
	var load := {}
	for far in [27.0, 14.0]:
		cam.fov = 20
		cam.look_at_from_position(Vector3(0.45, 0.79, 0.41) * far, Vector3(0, 0.9, 0))
		if far == 27.0:
			for i in 20:
				var s: Node3D = scenes[i % scenes.size()].instantiate()
				world.add_child(s)
				s.position = Vector3((i % 5 - 2) * 1.5, 0, (i / 5 - 1.5) * 1.5)
				var ap: AnimationPlayer = s.find_child("AnimationPlayer", true, false)
				var l := ap.get_animation_list()
				ap.play(l[i % l.size()])
		for k in 4:
			await process_frame
		load[str(far)] = {"draws": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME), "triangles": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)}
	out["twenty_figures"] = load
	out["texture_megabytes"] = RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1e6
	print("REPORT " + JSON.stringify(out))
	quit()
