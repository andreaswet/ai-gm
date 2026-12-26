extends RefCounted
## Puts plain Godot shapes together into one mesh with its colours in the corners, so that a
## tree or a whole figure is one draw.

const PAINTED := preload("res://light/painted.gdshader")
const SEE_THROUGH := preload("res://light/painted_hair.gdshader")
const HAIR := "res://light/hair.gdshader"  ## Not preloaded: only the desktop renderer can read it.

var _points := PackedVector3Array()
var _normals := PackedVector3Array()
var _colours := PackedColorArray()
var _bones := PackedInt32Array()
var _weights := PackedFloat32Array()
var _corners := PackedInt32Array()

static var before := false  ## Whether all is drawn as before the overhaul; see light/before.gd.
static var _paint: Material


## The one material of everything built here: the colours are in the mesh.
static func paint() -> Material:
	if _paint == null and before:
		var old := StandardMaterial3D.new()
		old.vertex_color_use_as_albedo = true
		old.roughness = 0.9
		_paint = old
	elif _paint == null:
		_paint = ShaderMaterial.new()
		(_paint as ShaderMaterial).shader = PAINTED
	return _paint


## A finished model's mesh in the view's light: each material keeps its textures and numbers.
static func painted(model: Mesh) -> Mesh:
	for part in model.get_surface_count():
		var old := model.surface_get_material(part) as BaseMaterial3D
		if before or old == null:
			continue
		var paint_now := ShaderMaterial.new()
		var whole := old.transparency == BaseMaterial3D.TRANSPARENCY_DISABLED
		var hair := not whole and old.resource_name.ends_with("_hair") and _on_desktop()
		paint_now.shader = PAINTED if whole else load(HAIR) if hair else SEE_THROUGH
		paint_now.set_shader_parameter("tint", old.albedo_color)
		paint_now.set_shader_parameter("colour_map", old.albedo_texture)
		paint_now.set_shader_parameter("corners", 1.0 if old.vertex_color_use_as_albedo else 0.0)
		paint_now.set_shader_parameter("corners_are_light", not old.vertex_color_is_srgb)
		paint_now.set_shader_parameter("normal_map", old.normal_texture)
		paint_now.set_shader_parameter("relief", old.normal_scale if old.normal_enabled else 0.0)
		paint_now.set_shader_parameter("surface_map", old.roughness_texture)
		if not hair:  # hair has a roughness of its own, and its picture says how each hair differs
			paint_now.set_shader_parameter("roughness", old.roughness)
		paint_now.set_shader_parameter("metal", old.metallic)
		paint_now.set_shader_parameter("skin", 0.5 if old.resource_name.ends_with("_skin") else 0.0)
		model.surface_set_material(part, paint_now)
	return model


static func _on_desktop() -> bool:
	return RenderingServer.get_current_rendering_method() == "forward_plus"


## Adds a shape at a place, moving with a bone where the mesh has a skeleton.
func add(shape: PrimitiveMesh, at: Transform3D, colour: Color, bone := 0) -> void:
	var arrays := shape.get_mesh_arrays()
	var first := _points.size()
	var turn := at.basis.inverse().transposed()
	for point: Vector3 in arrays[Mesh.ARRAY_VERTEX]:
		_points.append(at * point)
		_colours.append(colour)
		_bones.append_array([bone, 0, 0, 0])
		_weights.append_array([1.0, 0.0, 0.0, 0.0])
	for normal: Vector3 in arrays[Mesh.ARRAY_NORMAL]:
		_normals.append((turn * normal).normalized())
	for corner: int in arrays[Mesh.ARRAY_INDEX]:
		_corners.append(first + corner)


func box(size: Vector3, centre: Vector3, colour: Color, bone := 0) -> void:
	var shape := BoxMesh.new()
	shape.size = size
	add(shape, Transform3D(Basis(), centre), colour, bone)


## A round post from one point to another, as thick at each end as given.
func post(from: Vector3, to: Vector3, thick: float, thin: float, colour: Color, bone := 0) -> void:
	var shape := CylinderMesh.new()
	shape.bottom_radius = thick
	shape.top_radius = thin
	shape.height = from.distance_to(to)
	shape.radial_segments = 10
	shape.rings = 0
	add(shape, Transform3D(Basis(Quaternion(Vector3.UP, (to - from).normalized())), (from + to) / 2.0), colour, bone)


func ball(centre: Vector3, half: Vector3, colour: Color, bone := 0) -> void:
	var shape := SphereMesh.new()
	shape.radius = 1.0
	shape.height = 2.0
	shape.radial_segments = 12
	shape.rings = 6
	add(shape, Transform3D(Basis.from_scale(half), centre), colour, bone)


func mesh(with_bones := false) -> ArrayMesh:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = _points
	arrays[Mesh.ARRAY_NORMAL] = _normals
	arrays[Mesh.ARRAY_COLOR] = _colours
	arrays[Mesh.ARRAY_INDEX] = _corners
	if with_bones:
		arrays[Mesh.ARRAY_BONES] = _bones
		arrays[Mesh.ARRAY_WEIGHTS] = _weights
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	out.surface_set_material(0, paint())
	return out
