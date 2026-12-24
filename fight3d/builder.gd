extends RefCounted
## Puts plain Godot shapes together into one mesh with its colours in the corners, so that a
## tree or a whole figure is one draw.

var _points := PackedVector3Array()
var _normals := PackedVector3Array()
var _colours := PackedColorArray()
var _bones := PackedInt32Array()
var _weights := PackedFloat32Array()
var _corners := PackedInt32Array()

static var _paint: StandardMaterial3D


## The one material of everything built here: the colours are in the mesh.
static func paint() -> StandardMaterial3D:
	if _paint == null:
		_paint = StandardMaterial3D.new()
		_paint.vertex_color_use_as_albedo = true
		_paint.roughness = 0.9
	return _paint


## Adds a shape at a place, moving with a bone where the mesh has a skeleton.
func add(shape: PrimitiveMesh, at: Transform3D, colour: Color, bone := 0) -> void:
	var arrays := shape.get_mesh_arrays()
	var first := _points.size()
	var turn := at.basis.inverse().transposed()
	var linear := colour.srgb_to_linear()
	for point: Vector3 in arrays[Mesh.ARRAY_VERTEX]:
		_points.append(at * point)
		_colours.append(linear)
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
