extends Node3D
## A finished place from the setting's own files (issue #1097): its shapes and pictures, and where
## each of its boards lies in it. It is one ZIP that lies over the project's own files; README.md
## says what is in it. The page or the program fetches it before the view starts.

const Builder := preload("res://builder.gd")
const KINDS := {
	"solid": preload("res://surfaces/solid.gdshader"),
	"sheet": preload("res://surfaces/sheet.gdshader"),
	"cut": preload("res://surfaces/cut.gdshader"),
	"laid_on": preload("res://surfaces/laid_on.gdshader"),
	"rock": preload("res://surfaces/rock.gdshader"),
	"turf": preload("res://surfaces/turf.gdshader"),
	"flame": preload("res://surfaces/flame.gdshader"),
	"lamp_glass": preload("res://surfaces/lamp_glass.gdshader"),
	"window": preload("res://surfaces/window.gdshader"),
	"water": preload("res://surfaces/water.gdshader"),
}
const CLEAR := ["flame", "lamp_glass", "window", "water"]  ## They stand in no lamp's way, nor in the sun's.
const HALO := preload("res://surfaces/halo.gdshader")
const MOST_LAMPS := 24  ## The nearest ones light a board; each costs time at every corner of every shape.
const FOLDER := "res://place/"

static var file := "/place.zip"  ## Where the page puts it. The program sets its own.

var _about := {}
var _files: Array[String] = []
var _pictures := {}
var _lamps_at: ImageTexture


func _init() -> void:
	var packed := ZIPReader.new()
	if not FileAccess.file_exists(file) or packed.open(file) != OK:
		return
	_files.assign(packed.get_files())
	# It may lie over another place, but over nothing of the project itself.
	if _files.all(func(each: String) -> bool: return each.begins_with("place/")) and ProjectSettings.load_resource_pack(file):
		_about = JSON.parse_string(FileAccess.get_file_as_string(FOLDER + "place.json"))


## Draws the place round this board and gives the heights of the ground under it, ``corners`` of
## them, as ground.gd counts them. Nothing when the place doesn't have the board, or was made for
## one of another size.
func show_board(id: String, corners: int) -> PackedFloat32Array:
	var heights := PackedFloat32Array()
	var boards: Dictionary = _about.get("boards", {})
	if boards.has(id):
		heights = FileAccess.get_file_as_bytes(FOLDER + "boards/%s.heights" % id).to_float32_array()
	visible = heights.size() == corners
	if not visible:
		return PackedFloat32Array()
	if get_child_count() == 0:
		_draw()
	position = -Vector3(boards[id].at[0], 0, boards[id].at[1])
	_light_lamps()
	return heights


## Hands the lamps nearest to the board to every shader, where they are now.
func _light_lamps() -> void:
	var lamps: Array = _about.get("lamps", [])
	var where := func(lamp: Dictionary) -> Vector3: return Vector3(lamp.at[0], lamp.at[1], lamp.at[2]) + position
	lamps.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return where.call(a).length() < where.call(b).length())
	var count := mini(lamps.size(), MOST_LAMPS)
	var table := Image.create_empty(maxi(count, 1), 2, false, Image.FORMAT_RGBAF)
	for lamp in count:
		var at: Vector3 = where.call(lamps[lamp])
		table.set_pixel(lamp, 0, Color(at.x, at.y, at.z, lamps[lamp].strength))
		table.set_pixel(lamp, 1, Color(lamps[lamp].colour as String).srgb_to_linear())
	_lamps_at = ImageTexture.create_from_image(table)
	RenderingServer.global_shader_parameter_set("light_lamps_at", _lamps_at)
	RenderingServer.global_shader_parameter_set("light_lamps_count", count)


func _draw() -> void:
	var paints := {}
	for each in _files:
		if not each.begins_with("place/shapes/") or each.ends_with("/"):
			continue
		var called := each.get_file().get_slice(".", 0)
		if not paints.has(called):
			paints[called] = _paint(_about.looks.get(called, {}))
		var shape := MeshInstance3D.new()
		shape.mesh = load("res://" + each)
		shape.material_override = paints[called]
		if _about.looks.get(called, {}).get("kind") in CLEAR:
			shape.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(shape)
	_draw_halos()


## The glow in the air round every lamp, all in one draw.
func _draw_halos() -> void:
	var lamps: Array = _about.get("lamps", [])
	var halos := MultiMesh.new()
	halos.transform_format = MultiMesh.TRANSFORM_3D
	halos.use_colors = true
	halos.mesh = QuadMesh.new()
	halos.instance_count = lamps.size()
	for at in lamps.size():
		var lamp: Dictionary = lamps[at]
		var size: float = 1.07 * sqrt(lamp.strength)
		var where := Vector3(lamp.at[0], lamp.at[1], lamp.at[2])
		halos.set_instance_transform(at, Transform3D(Basis.from_scale(Vector3.ONE * size), where))
		halos.set_instance_color(at, Color(lamp.colour as String).srgb_to_linear() * 0.4)
	var paint := ShaderMaterial.new()
	paint.shader = HALO
	var drawn := MultiMeshInstance3D.new()
	drawn.multimesh = halos
	drawn.material_override = paint
	drawn.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(drawn)


## A look is its ``kind`` and the names and values of that shader's own settings. A text is a colour,
## as "#rrggbb", or for ``picture`` and ``turf`` a picture's name. Its slopes lie beside the picture,
## as "<name>_slopes".
func _paint(look: Dictionary) -> ShaderMaterial:
	var out := ShaderMaterial.new()
	out.shader = KINDS[look.get("kind", "solid")]
	out.render_priority = -1 if look.get("kind") == "water" else 0  # what is marked on the squares is drawn over it
	var types := {}
	for setting in out.shader.get_shader_uniform_list():
		types[setting.name] = setting.type
	for setting: String in look:
		var value: Variant = look[setting]
		if setting in ["picture", "turf"]:
			out.set_shader_parameter(setting, _picture(value))
			out.set_shader_parameter("slopes" if setting == "picture" else "turf_slopes", _picture(value + "_slopes"))
		elif value is Array and types.get(setting) == TYPE_COLOR:  # only a Color is turned into light on a desktop
			out.set_shader_parameter(setting, Color(value[0], value[1], value[2]))
		elif value is Array:
			out.set_shader_parameter(setting, Vector3(value[0], value[1], value[2]))
		elif setting != "kind":
			out.set_shader_parameter(setting, Color(value) if value is String else value)
	return out


func _picture(called: String) -> Texture2D:
	if not _pictures.has(called):
		var file := FOLDER + "pictures/%s.webp" % called
		_pictures[called] = null
		if FileAccess.file_exists(file):
			var image := Image.new()
			image.load_webp_from_buffer(FileAccess.get_file_as_bytes(file))
			image.generate_mipmaps()
			_pictures[called] = ImageTexture.create_from_image(image)
	return _pictures[called]
