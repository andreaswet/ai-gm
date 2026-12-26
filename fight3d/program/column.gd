extends Control
## What the plain screens share: one column of dark glass in the middle of the window.

const Look := preload("res://program/look.gd")
var program: Node
var told: Dictionary
var wide := 448
var column := VBoxContainer.new()
var _said := Look.words("", 17)


func _ready() -> void:
	var ground := TextureRect.new()
	var shade := GradientTexture2D.new()
	shade.fill = GradientTexture2D.FILL_RADIAL
	shade.fill_from = Vector2(0.4, 0.3)
	shade.fill_to = Vector2(1.2, 1.1)
	shade.gradient = Gradient.new()
	shade.gradient.colors = PackedColorArray([Look.FACING, Look.CANVAS])
	ground.texture = shade
	ground.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	ground.set_anchors_preset(PRESET_FULL_RECT)
	add_child(ground)

	var middle := CenterContainer.new()
	middle.set_anchors_preset(PRESET_FULL_RECT)
	add_child(middle)
	var glass := PanelContainer.new()
	var box := Look.plate(Look.GLASS, Look.GOLD, 1, 12)
	box.set_content_margin_all(32)
	glass.add_theme_stylebox_override("panel", box)
	middle.add_child(glass)
	column.custom_minimum_size.x = wide - 64
	column.add_theme_constant_override("separation", 12)
	glass.add_child(column)
	_fill()


## What each screen puts in the column.
func _fill() -> void:
	pass


func title(text: String, size := 40) -> void:
	var label := Look.words(text, size, Look.BRASS, Look.display)
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	column.add_child(label)
	_said.accessibility_live = DisplayServer.LIVE_ASSERTIVE
	_said.hide()
	column.add_child(_said)


## What went wrong, below the title, and everything can be pressed again.
func say(words: String, colour := Look.BAD) -> void:
	wait(false)
	_said.text = words
	_said.visible = words != ""
	_said.add_theme_color_override("font_color", colour)


func button(text: String, pressed: Callable, kind := "Button") -> Button:
	var made := Button.new()
	made.text = text
	made.theme_type_variation = kind if kind != "Button" else ""
	made.custom_minimum_size.y = 44
	made.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	made.pressed.connect(pressed)
	column.add_child(made)
	return made


## While the server answers, nothing can be pressed twice.
func wait(waiting := true) -> void:
	for each: Node in column.find_children("*", "", true, false):
		if each is BaseButton:
			each.disabled = waiting
		elif each is LineEdit:
			each.editable = not waiting
	column.modulate.a = 0.6 if waiting else 1.0
