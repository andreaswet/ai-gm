extends RefCounted
## Gives a loaded character or weapon the game's shading, from a style file's "shader" part.


static func meshes(n: Node, out: Array = []) -> Array:
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		meshes(c, out)
	return out


static func apply(n: Node, style: Dictionary) -> void:
	for m in meshes(n):
		for i in m.mesh.get_surface_count():
			var src = m.mesh.surface_get_material(i)
			if not (src is BaseMaterial3D):
				continue
			var mat := ShaderMaterial.new()
			mat.shader = load("res://%s.gdshader" % style.get("shading", "toon"))
			mat.set_shader_parameter("colour_map", src.albedo_texture)
			mat.set_shader_parameter("normal_map", src.normal_texture)
			mat.set_shader_parameter("surface_map", src.orm_texture if src is ORMMaterial3D else (src.roughness_texture if src.roughness_texture else src.ao_texture))
			if style.get("shading") == "painted":  # the game's own shader: it reads all of the third picture, and the mesh has no colours
				var own := {"relief": 1.0, "roughness": 1.0, "metal": 1.0, "corners": 0.0, "skin": 0.5 * float(src.resource_name.ends_with("_skin"))}
				if src.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:  # hair with loose ends: the fourth channel says where it is
					own["cut"] = src.alpha_scissor_threshold
				for k in own:
					mat.set_shader_parameter(k, own[k])
			for k in style:
				if k == "shading":
					continue
				elif k == "outline":
					if style[k] > 0.0:
						var o := ShaderMaterial.new()
						o.shader = load("res://outline.gdshader")
						o.set_shader_parameter("width", style[k])
						mat.next_pass = o
				elif style[k] is Array:
					mat.set_shader_parameter(k, Color(style[k][0], style[k][1], style[k][2]))
				else:
					mat.set_shader_parameter(k, style[k])
			if mat.get_shader_parameter("cut"):
				mat.set_shader_parameter("strokes", 0.0)
			m.set_surface_override_material(i, mat)


static func holes(n: Node) -> void:
	for m in meshes(n):
		for i in m.mesh.get_surface_count():
			var src = m.mesh.surface_get_material(i)
			var mat := ShaderMaterial.new()
			mat.shader = load("res://holes.gdshader")
			if src is BaseMaterial3D and src.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
				mat.set_shader_parameter("colour_map", src.albedo_texture)
				mat.set_shader_parameter("cut", src.alpha_scissor_threshold)
			m.set_surface_override_material(i, mat)
