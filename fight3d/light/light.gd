class_name Light
extends Node3D
## The sun, its shadows, the sky and the air, for one time of day. Every shader of the view reads
## them through light.gdshaderinc, from the shared values set here.

const SKY := preload("res://light/sky.gdshader")

var _sun := DirectionalLight3D.new()
var _people_light := 1.0
var _around := Vector3.ZERO  # where the fight is, x and z, and how wide
var _air := Environment.new()


func _ready() -> void:
	_sun.shadow_enabled = true
	_sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	_sun.directional_shadow_fade_start = 0.95
	_sun.shadow_bias = 0.05
	_sun.shadow_normal_bias = 1.6
	_sun.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_ONLY
	add_child(_sun)
	var paint := ShaderMaterial.new()
	paint.shader = SKY
	var sky := Sky.new()
	sky.sky_material = paint
	sky.radiance_size = Sky.RADIANCE_SIZE_32
	_air.background_mode = Environment.BG_SKY
	_air.sky = sky
	# The shaders bring this light themselves; see light.gdshaderinc.
	_air.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	_air.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	var world := WorldEnvironment.new()
	world.environment = _air
	add_child(world)


func show_mood(called: String) -> void:
	var mood: Mood = load("res://light/%s.tres" % called)
	_sun.light_color = mood.sun
	_sun.light_energy = mood.strength
	_sun.light_angular_distance = mood.softness
	_sun.rotation = Vector3(-deg_to_rad(mood.height), deg_to_rad(mood.from), 0)
	var way := Basis.from_euler(_sun.rotation) * Vector3.BACK
	_share("light_sun", Vector4(way.x, way.y, way.z, mood.clouds))
	_share("light_sky", _real(mood.sky))
	_share("light_ground", _real(mood.ground))
	_share("light_below", _real(mood.below))
	_share("light_haze", _with(_real(mood.haze), mood.thickness))
	_share("light_glow", _with(_real(mood.glow), mood.warm_edge))
	_share("light_grade", Vector4(mood.exposure, mood.contrast, mood.richness, mood.rich_shade))
	_share("light_known", Vector2(mood.known, mood.known_light))
	_share("light_calm", Vector4(mood.calm, mood.calm_away, mood.light_away, mood.people_rich))
	_people_light = mood.people_light
	_gather()
	_share("light_lamps", mood.lamps)


## Spends the shadows' detail on what the camera sees: the nearer it is, the finer they are.
func follow(camera: Camera3D) -> void:
	var pitch := asin(clampf(camera.global_basis.z.y, -1.0, 1.0)) - deg_to_rad(camera.fov) / 2.0
	var far := camera.global_position.y / sin(maxf(pitch, 0.15))
	_sun.directional_shadow_max_distance = clampf(far * 1.1 + 4.0, 30.0, 90.0)


## Around these places the fight is, and there the view is at its clearest. It goes there little by
## little when ``time`` has passed since the last call.
func gather(people: Array[Vector3], time: float) -> void:
	var box := AABB(people[0], Vector3.ZERO)
	for spot in people:
		box = box.expand(spot)
	var middle := box.get_center()
	var there := Vector3(middle.x, middle.z, maxf(box.size.length() / 2.0 + 1.5, 5.0))
	_around = _around.lerp(there, 1.0 - exp(-2.0 * time)) if _around else there
	_gather()


func _gather() -> void:
	_share("light_fight", _with(_around if _around else Vector3(0, 0, 999), _people_light))


static func _share(called: String, value: Variant) -> void:
	RenderingServer.global_shader_parameter_set(called, value)


static func _real(colour: Color) -> Vector3:
	var real := colour.srgb_to_linear()
	return Vector3(real.r, real.g, real.b)


static func _with(three: Vector3, fourth: float) -> Vector4:
	return Vector4(three.x, three.y, three.z, fourth)
