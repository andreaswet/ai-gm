extends Node
## The light net on the bottom of shallow water, worked out from the waves that are drawn above it
## (surfaces/net.gdshaderinc). It covers what the camera sees of the water and no more, so it is
## finest from near by.

const RAYS := preload("res://surfaces/net_rays.gdshader")
const NET := preload("res://surfaces/net.gdshader")
const FINEST := 0.03  ## Metres to a pixel.
const SIZE := 768  ## Pixels along a side.

var _passes: Array[SubViewport] = []
var _shared: Array[ShaderMaterial] = []  # both passes'
var _water: ShaderMaterial
var _level := 0.0
var _around := Rect2()  # where there is water


## The net under this water, whose surface has these points. ``depths`` says how deep it is, over
## the part of the world that ``across`` names.
func setup(water: ShaderMaterial, points: Array[Vector3], depths: Texture2D, across: Rect2, swell: float) -> void:
	_water = water
	var box := AABB(points[0], Vector3.ZERO)
	for point in points:
		box = box.expand(point)
	_level = box.position.y
	_around = Rect2(box.position.x, box.position.z, box.size.x, box.size.z)
	for shader: Shader in [RAYS, NET]:
		var canvas := SubViewport.new()
		canvas.size = Vector2i(SIZE, SIZE)
		canvas.disable_3d = true
		canvas.transparent_bg = true  # or there would be next to no room for a fourth number
		canvas.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		var paper := ColorRect.new()
		paper.size = canvas.size
		paper.material = ShaderMaterial.new()
		paper.material.shader = shader
		paper.material.set_shader_parameter("depths", depths)
		paper.material.set_shader_parameter("depths_area", _four(across))
		canvas.add_child(paper)
		_passes.append(canvas)
		_shared.append(paper.material)
	_shared[0].set_shader_parameter("swell", swell)
	_shared[1].set_shader_parameter("rays", _passes[0].get_texture())
	_passes[1].add_child(_passes[0])  # so that it is drawn first
	add_child(_passes[1])
	_water.set_shader_parameter("net", _passes[1].get_texture())


func _process(_delta: float) -> void:
	var camera := get_viewport().get_camera_3d()
	if camera and _water:
		_follow(camera)


## Lays the net under what the camera sees. It moves by whole pixels, so that it doesn't tremble.
func _follow(camera: Camera3D) -> void:
	var window := get_viewport().get_visible_rect().size
	var seen := Rect2()
	for corner: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(0, 1), Vector2(1, 1)]:
		var from := camera.project_ray_origin(corner * window)  # it stands aside of itself, to leave room for the panels
		var way := camera.project_ray_normal(corner * window)
		var spot := from + way * (from.y - _level) / maxf(-way.y, 0.05)
		var flat := Vector2(spot.x, spot.z)
		seen = seen.expand(flat) if seen else Rect2(flat, Vector2(0.01, 0.01))
	seen = seen.grow(1.0).intersection(_around)
	if not seen.has_area():
		return
	var step := maxf(FINEST, maxf(seen.size.x, seen.size.y) / (SIZE - 2))
	step = FINEST * pow(2.0, ceilf(log(step / FINEST) / log(2.0) * 2.0) / 2.0)
	var area := Rect2((seen.position / step).floor() * step, Vector2.ONE * step * SIZE)
	_water.set_shader_parameter("net_area", _four(area))
	for one in _shared:
		one.set_shader_parameter("area", _four(area))
		one.set_shader_parameter("patch_size", step)


static func _four(rect: Rect2) -> Vector4:
	return Vector4(rect.position.x, rect.position.y, rect.size.x, rect.size.y)
