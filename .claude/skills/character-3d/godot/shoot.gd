extends SceneTree
## Photographs characters inside Godot, with the shading the game uses.
## godot --path <this folder> --rendering-driver opengl3 --script shoot.gd -- jobs.json

const Look := preload("res://look.gd")

var world: SubViewport
var sun: DirectionalLight3D
var cache := {}


func _initialize() -> void:
	var file: String = OS.get_cmdline_user_args()[0]
	var jobs: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(file))
	for job in jobs["scenes"]:
		await _scene(job)
	quit()


func v3(a, d := Vector3.ZERO) -> Vector3:
	return d if a == null else Vector3(a[0], a[1], a[2])


func col(a, d := Color.WHITE) -> Color:
	return d if a == null else Color(a[0], a[1], a[2])


func _load(path: String) -> Node3D:
	if not cache.has(path):
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		var err := doc.append_from_file(path, state)
		if err != OK:
			push_error("cannot open %s: %s" % [path, err])
			quit(1)
		cache[path] = doc.generate_scene(state, 30, false, false)  # keep still tracks: they undo the move before
	return cache[path].duplicate()


## The empty stage: sky, light, floor and the place around it.
func _stage(job: Dictionary) -> void:
	world = SubViewport.new()
	world.own_world_3d = true
	world.msaa_3d = Viewport.MSAA_4X
	world.transparent_bg = job.get("cut_out", false)
	world.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(world)
	var env := Environment.new()
	env.background_mode = Environment.BG_CLEAR_COLOR if job.get("cut_out", false) else Environment.BG_COLOR
	env.background_color = col(job.get("background"), Color(0.62, 0.66, 0.70))
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = col(job.get("ambient"), Color(0.70, 0.76, 0.88))
	env.ambient_light_energy = job.get("ambient_energy", 0.34)
	var we := WorldEnvironment.new()
	we.environment = env
	world.add_child(we)
	sun = DirectionalLight3D.new()
	world.add_child(sun)
	sun.look_at_from_position(v3(job.get("sun"), Vector3(-2.2, 3.4, 3.0)), Vector3.ZERO)
	sun.light_color = col(job.get("sun_colour"), Color(1.0, 0.985, 0.955))
	sun.light_energy = job.get("sun_energy", 1.0)
	if job.has("mood"):
		_mood(job["mood"])
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = job.get("shadow_distance", 14.0)
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.shadow_bias = 0.1
	sun.shadow_normal_bias = 2.0
	for l in job.get("lamps", []):
		var o := OmniLight3D.new()
		world.add_child(o)
		o.position = v3(l["pos"])
		o.light_color = col(l["colour"])
		o.light_energy = l["energy"]
		o.omni_range = l["range"]
		o.shadow_enabled = l.get("shadow", false)
	if job.get("floor", true):
		var g := MeshInstance3D.new()
		var pm := PlaneMesh.new()
		pm.size = Vector2(60, 60)
		g.mesh = pm
		var gm := StandardMaterial3D.new()
		gm.albedo_color = col(job.get("floor_colour"), Color(0.52, 0.55, 0.57))
		gm.roughness = 1.0
		gm.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
		g.material_override = gm
		world.add_child(g)
	if job.has("place"):
		var place := _load(job["place"])
		world.add_child(place)
		for m in Look.meshes(place):
			for h in job.get("hide", []):
				if String(m.name).begins_with(h):
					m.visible = false
			for i in m.mesh.get_surface_count():
				var mat = m.mesh.surface_get_material(i)
				if mat is BaseMaterial3D and mat.emission_enabled:  # flames: their own colour, not white
					mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
					mat.albedo_texture = mat.emission_texture
					mat.albedo_color = Color.WHITE if mat.emission_texture else Color(1.0, 0.62, 0.2)


func _scene(job: Dictionary) -> void:
	_stage(job)
	var actors := []
	for m in job["models"]:
		var n := _load(m["path"])
		world.add_child(n)
		n.position = v3(m.get("pos"))
		n.rotation_degrees.y = m.get("yaw", 0.0)
		if job.get("holes", false):
			Look.holes(n)
		elif job.get("plain", false):  # the bare shape in one grey, without colours, drawn folds or outlines
			var grey := StandardMaterial3D.new()
			grey.albedo_color = Color(0.72, 0.70, 0.67)
			grey.roughness = 0.9
			grey.cull_mode = BaseMaterial3D.CULL_DISABLED
			for q in Look.meshes(n):
				q.material_override = grey
		elif m.get("toon", true):
			Look.apply(n, job.get("style", {}))
		for k in m.get("morphs", {}):
			for q in Look.meshes(n):
				var i: int = q.find_blend_shape_by_name(k)
				if i >= 0:
					q.set_blend_shape_value(i, m["morphs"][k])
		var ap: AnimationPlayer = n.find_child("AnimationPlayer", true, false)
		actors.append([n, ap, m])
		if m.has("held"):
			_hold(n, m["held"], job)
	var cam := Camera3D.new()
	world.add_child(cam)
	for c in job["cameras"]:
		world.size = Vector2i(c["size"][0], c["size"][1])
		if c.has("ortho"):
			cam.projection = Camera3D.PROJECTION_ORTHOGONAL
			cam.size = c["ortho"]
			# close up, all of the shadow map goes to what is near: otherwise one of its points is three millimetres wide
			var far := v3(c["pos"]).distance_to(v3(c["look"]))
			var close: bool = c["ortho"] < 0.7 and far > 2.0
			cam.near = far - 1.3 if close else 0.05
			cam.far = far + 60.0  # the depth is cut into equal steps: over the usual four kilometres they are a quarter of a millimetre, and hairs that lie on each other flicker
			sun.directional_shadow_max_distance = far + 1.3 if close else job.get("shadow_distance", 14.0)
		else:
			cam.projection = Camera3D.PROJECTION_PERSPECTIVE
			cam.fov = c.get("fov", 30.0)
			cam.near = 0.05
		cam.look_at_from_position(v3(c["pos"]), v3(c["look"]))
		for i in actors.size():
			# "states" gives every figure its own move, moment, place and face in this picture
			var st: Dictionary = c["states"][i] if c.has("states") else c
			_pose(actors[i], st)
		await process_frame
		await process_frame
		var im := world.get_texture().get_image()
		im.convert(Image.FORMAT_RGBA8 if job.get("cut_out", false) else Image.FORMAT_RGB8)
		if c["out"].ends_with(".jpg"):
			im.save_jpg(c["out"], 0.93)
		else:
			im.save_png(c["out"])
	world.queue_free()
	await process_frame


## The game's own light (light.gdshaderinc, the same file as in the game). The names are those of its moods.
func _mood(m: Dictionary) -> void:
	if m.has("from"):  # degrees from the front to his left, and above the horizon; otherwise the sun of the scene
		sun.rotation = Vector3(-deg_to_rad(m["height"]), deg_to_rad(m["from"]), 0)
	sun.light_color = col(m.get("sun"), Color.WHITE)
	sun.light_energy = m.get("strength", 1.0)
	var way := sun.transform.basis * Vector3.BACK
	var real := func(k: String, w = null):
		var c := col(m.get(k), Color.BLACK).srgb_to_linear()
		return Vector3(c.r, c.g, c.b) if w == null else Vector4(c.r, c.g, c.b, w)
	var all := {
		"light_sun": Vector4(way.x, way.y, way.z, 0.0),
		"light_sky": real.call("sky"),
		"light_ground": real.call("ground"),
		"light_below": real.call("ground"),
		"light_haze": real.call("haze", 0.0),
		"light_glow": real.call("glow", m.get("warm_edge", 0.0)),
		"light_grade": Vector4(m.get("exposure", 1.0), m.get("contrast", 1.0), m.get("richness", 1.0), m.get("rich_shade", 1.0)),
	}
	for k in all:
		RenderingServer.global_shader_parameter_set(k, all[k])


func _pose(a: Array, st: Dictionary) -> void:
	var sk: Skeleton3D = a[0].find_child("Skeleton3D", true, false)
	var ap: AnimationPlayer = a[1]
	var clip: String = st.get("clip", a[2].get("clip", ""))
	if ap and ap.has_animation(clip):
		var old := []
		if st.has("from"):  # still leaving another move: mix the two
			_seek(ap, st["from"]["clip"], st["from"]["time"])
			for i in sk.get_bone_count():
				old.append(sk.get_bone_pose(i))
		_seek(ap, clip, st.get("time", a[2].get("time", 0.0)))
		for i in old.size():
			sk.set_bone_pose(i, old[i].interpolate_with(sk.get_bone_pose(i), st["from"]["done"]))
		# hand-placed instead of BoneAttachment3D, which can lag a frame behind a paused clip
		for w in sk.get_children():
			if w.has_meta("bone"):
				w.transform = sk.get_bone_global_pose(w.get_meta("bone"))
	if st.has("at"):
		a[0].position = v3(st["at"])
	if st.has("yaw"):
		a[0].rotation_degrees.y = st["yaw"]
	for k in st.get("morphs", {}):
		for q in Look.meshes(a[0]):
			var i: int = q.find_blend_shape_by_name(k)
			if i >= 0:
				q.set_blend_shape_value(i, st["morphs"][k])


func _seek(ap: AnimationPlayer, clip: String, t: float) -> void:
	ap.play(clip)
	ap.seek(t, true)
	ap.pause()


func _hold(n: Node, held: Dictionary, job: Dictionary) -> void:
	var sk: Skeleton3D = n.find_child("Skeleton3D", true, false)
	for bone in held:
		var w := _load(held[bone])
		Look.apply(w, job.get("style", {}))
		sk.add_child(w)
		w.set_meta("bone", sk.find_bone(bone))
