extends Node3D
## Self-contained test scene: five heads with generated hair cards.
## Run with "-- --shot=path.png" to save a picture and quit. Add --back for back light only.

const COLORS := {
	"black": Vector3(0.010, 0.008, 0.007), "brown": Vector3(0.10, 0.045, 0.02),
	"red": Vector3(0.30, 0.07, 0.02), "blond": Vector3(0.48, 0.25, 0.09),
	"white": Vector3(0.80, 0.76, 0.70) }

var pivot := Node3D.new()

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var hair_mesh := make_hair(1100, 7)
	var map := make_hair_map(512, 48, 3)
	add_child(pivot)
	var i := 0
	for key: String in COLORS:
		var head := MeshInstance3D.new()
		var ball := SphereMesh.new()
		ball.radius = 0.095
		ball.height = 0.24
		head.mesh = ball
		var skin := StandardMaterial3D.new()
		skin.albedo_color = Color(0.72, 0.52, 0.42)
		skin.roughness = 0.6
		head.material_override = skin
		head.position = Vector3((i - 2) * 0.34, 0.0, 0.0)
		add_child(head)
		var hair := MeshInstance3D.new()
		hair.mesh = hair_mesh
		var mat := ShaderMaterial.new()
		mat.shader = load("res://hair_cards.gdshader")
		var c: Vector3 = COLORS[key]
		var col := Color(c.x, c.y, c.z).linear_to_srgb()    # source_color uniforms expect sRGB
		mat.set_shader_parameter("root_color", col)
		mat.set_shader_parameter("tip_color", col.lightened(0.08))
		mat.set_shader_parameter("hair_map", map)
		hair.material_override = mat
		head.add_child(hair)
		i += 1

	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.22, 0.23, 0.25)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.92, 0.95, 1.0)
	env.ambient_light_energy = 0.12 if "--back" in args else 0.45
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	if not "--back" in args:
		add_light(Vector3(-35, -30, 0), 1.6)
	add_light(Vector3(-25, 160, 0), 2.5 if "--back" in args else 1.0)

	get_viewport().use_taa = "--taa" in args
	var cam := Camera3D.new()
	cam.fov = 28
	cam.near = 0.02
	cam.position = Vector3(0, 0.02, 2.15)
	add_child(cam)
	cam.look_at(Vector3(0, -0.05, 0))
	for a in args:
		if a == "--close":
			cam.position = Vector3(0.62, 0.10, 0.75)
			cam.look_at(Vector3(0.34, -0.03, 0))
	for a in args:
		if a.begins_with("--shot="):
			for f in 12: await get_tree().process_frame
			await RenderingServer.frame_post_draw
			get_viewport().get_texture().get_image().save_png(a.trim_prefix("--shot="))
			get_tree().quit()

func add_light(rot: Vector3, energy: float) -> void:
	var l := DirectionalLight3D.new()
	l.rotation_degrees = rot
	l.light_energy = energy
	l.shadow_enabled = true
	l.directional_shadow_max_distance = 6.0     # keep small for sharp hair shadows
	l.shadow_bias = 0.03
	l.shadow_normal_bias = 0.5
	l.shadow_blur = 2.0                         # smooths the see-through hair shadows
	add_child(l)

func make_hair(cards: int, seed_value: int) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var base := 0
	const SEG := 12
	var radii := Vector3(0.095, 0.12, 0.095)
	for c in cards:
		var layer := float(c) / cards                       # inner cards first
		var az := rng.randf_range(0.0, TAU)
		var facing := maxf(sin(az), 0.0)                    # 1 = toward the face (+Z)
		var pol := lerpf(0.05, lerpf(1.75, 0.75, facing), sqrt(rng.randf()))
		var side_az := az if facing < 0.3 else (0.15 if cos(az) > 0.0 else PI - 0.15)
		var length := rng.randf_range(0.24, 0.32)
		var width := rng.randf_range(0.012, 0.020)
		var lift := 1.03 + 0.12 * layer
		var wave := rng.randf_range(-0.3, 0.3)
		var p := Vector3.ZERO
		var pts: Array[Vector3] = []
		var nrm: Array[Vector3] = []
		for s in SEG + 1:
			var t := float(s) / SEG
			var ang := pol + t * length / 0.105
			var az2 := lerp_angle(az, side_az, smoothstep(0.0, 0.5, t)) + wave * t * 0.4
			var l := lerpf(1.0, lift, smoothstep(0.0, 0.25, t))
			var limit := 1.75
			var d := Vector3(sin(minf(ang, limit)) * cos(az2), cos(minf(ang, limit)), sin(minf(ang, limit)) * sin(az2))
			p = d * radii * l
			if ang > limit: p.y -= (ang - limit) * 0.105     # past the ears: hang straight down
			pts.append(p)
			nrm.append(Vector3(d.x, d.y * 0.6, d.z).normalized())
		for s in SEG + 1:
			var dir := (pts[mini(s + 1, SEG)] - pts[maxi(s - 1, 0)]).normalized()
			var side := dir.cross(nrm[s]).normalized() * width * 0.5
			var ao := lerpf(0.45, 1.0, layer)
			for k in 2:
				st.set_color(Color(ao, ao, ao))
				st.set_normal(nrm[s])
				st.set_uv(Vector2(k, float(s) / SEG))
				st.add_vertex(pts[s] + side * (k * 2 - 1))
		for s in SEG:
			var q := base + s * 2
			for idx in [q, q + 1, q + 2, q + 1, q + 3, q + 2]: st.add_index(idx)
		base += (SEG + 1) * 2
	st.generate_tangents()
	return st.commit()

func make_hair_map(size: int, hairs: int, seed_value: int) -> ImageTexture:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	var img := Image.create(size, size, false, Image.FORMAT_RGB8)
	img.fill(Color(0, 0.5, 0.5))
	for h in hairs:
		var x0 := rng.randf_range(0.04, 0.96) * size
		var bend := rng.randf_range(-0.05, 0.05) * size
		var end := rng.randf_range(0.7, 1.0)
		var w := rng.randf_range(3.0, 7.0)
		var id := rng.randf()
		var occ := lerpf(0.55, 1.0, float(h) / hairs)
		for y in size:
			var t := float(y) / size
			if t > end: break
			var half := 0.5 * w * (1.0 - 0.8 * t / end)
			var cx := x0 + bend * sin(t * 4.0 + id * 6.0)
			for x in range(maxi(int(cx - half) - 1, 0), mini(int(cx + half) + 2, size)):
				var a := clampf(half + 0.5 - absf(x + 0.5 - cx), 0.0, 1.0)
				if a > 0.0:
					var old := img.get_pixel(x, y)
					img.set_pixel(x, y, Color(maxf(old.r, a), lerpf(old.g, id, a), lerpf(old.b, occ, a)))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)
