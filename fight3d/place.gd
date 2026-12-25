extends Node3D
## A finished place from the setting's own files (issue #1097): its shapes and pictures, and where
## each of its boards lies in it. It is one ZIP that lies over the project's own files; README.md
## says what is in it. The page fetches it before the view starts.

const Builder := preload("res://builder.gd")
const PAINT := preload("res://light/painted.gdshader")
const FILE := "/place.zip"  ## Where the page puts it.
const FOLDER := "res://place/"

var _boards := {}
var _pictures := {}
var _at := Vector3.INF  # the corner of the board shown, or nothing is drawn yet


func _init() -> void:
	if FileAccess.file_exists(FILE) and ProjectSettings.load_resource_pack(FILE, false):
		_boards = _read("place.json").get("boards", {})


## Draws the place round this board and gives the heights of the ground under it, ``corners`` of
## them, as ground.gd counts them. Nothing when the place doesn't have the board, or was made for
## one of another size.
func show_board(id: String, corners: int) -> PackedFloat32Array:
	var heights := PackedFloat32Array()
	if _boards.has(id):
		heights = FileAccess.get_file_as_bytes(FOLDER + "boards/%s.heights" % id).to_float32_array()
	visible = heights.size() == corners
	if not visible:
		return PackedFloat32Array()
	if not _at.is_finite():
		_draw()
	_at = Vector3(_boards[id].at[0], 0, _boards[id].at[1])
	position = -_at
	return heights


func _draw() -> void:
	var looks: Dictionary = _read("place.json").looks
	var paints := {}
	for file in ResourceLoader.list_directory(FOLDER + "shapes"):
		var called := file.get_slice(".", 0)
		if not paints.has(called):
			paints[called] = _paint(looks.get(called, {}))
		var shape := MeshInstance3D.new()
		shape.mesh = load(FOLDER + "shapes/" + file)
		shape.material_override = paints[called]
		add_child(shape)


## A look is the names and values of the shader's own settings, with colours as "#rrggbb", and
## ``picture``: what is painted on it. A picture's slopes lie beside it, as "<name>_slopes".
func _paint(look: Dictionary) -> ShaderMaterial:
	var out := ShaderMaterial.new()
	out.shader = PAINT
	out.set_shader_parameter("corners", 0.0)
	for setting: String in look:
		var value: Variant = look[setting]
		if setting == "picture":
			out.set_shader_parameter("colour_map", _picture(value))
			out.set_shader_parameter("normal_map", _picture(value + "_slopes"))
		else:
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


func _read(file: String) -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(FOLDER + file))
