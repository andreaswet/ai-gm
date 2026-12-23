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
			mat.shader = load("res://toon.gdshader")
			mat.set_shader_parameter("colour_map", src.albedo_texture)
			mat.set_shader_parameter("normal_map", src.normal_texture)
			mat.set_shader_parameter("surface_map", src.orm_texture if src is ORMMaterial3D else (src.roughness_texture if src.roughness_texture else src.ao_texture))
			for k in style:
				if k == "outline":
					if style[k] > 0.0:
						var o := ShaderMaterial.new()
						o.shader = load("res://outline.gdshader")
						o.set_shader_parameter("width", style[k])
						mat.next_pass = o
				elif style[k] is Array:
					mat.set_shader_parameter(k, Color(style[k][0], style[k][1], style[k][2]))
				else:
					mat.set_shader_parameter(k, style[k])
			m.set_surface_override_material(i, mat)


static func holes(n: Node) -> void:
	var mat := ShaderMaterial.new()
	mat.shader = load("res://holes.gdshader")
	for m in meshes(n):
		m.material_override = mat
