extends Control
## What opens over a screen: a plate of dark glass that shuts with Esc or a press beside it.

const Look := preload("res://program/look.gd")
var column := VBoxContainer.new()
var plate := PanelContainer.new()
var _back: Control


## In the middle of the window over a shade, or as a menu that hangs from ``corner``.
func _init(wide: float, corner := Vector2.INF) -> void:
	set_anchors_preset(PRESET_FULL_RECT)
	var is_menu := corner.is_finite()
	var shade := ColorRect.new()
	shade.color = Color.TRANSPARENT if is_menu else Color("04080a99")
	shade.set_anchors_preset(PRESET_FULL_RECT)
	shade.gui_input.connect(_pressed_beside)
	add_child(shade)
	var box := Look.plate(Color(Look.GLASS, 1), Look.RULE, 1, 10)
	box.set_content_margin_all(8 if is_menu else 28)
	plate.add_theme_stylebox_override("panel", box)
	column.add_theme_constant_override("separation", 0 if is_menu else 12)
	column.custom_minimum_size.x = wide
	plate.add_child(column)
	if is_menu:
		add_child(plate)
		plate.set_anchors_preset(PRESET_TOP_RIGHT)
		plate.grow_horizontal = GROW_DIRECTION_BEGIN
		plate.position = corner
	else:
		var middle := CenterContainer.new()
		middle.set_anchors_preset(PRESET_FULL_RECT)
		middle.mouse_filter = MOUSE_FILTER_IGNORE
		middle.add_child(plate)
		add_child(middle)


func _ready() -> void:
	_back = get_viewport().gui_get_focus_owner()


func words(text: String, size := 17, colour := Look.INK, font: Font = null) -> Label:
	var label := Look.words(text, size, colour, font)
	column.add_child(label)
	return label


## A line to press. It shuts this first, so that ``pressed`` can open something else.
func line(text: String, pressed: Callable, kind := "Button") -> Button:
	var made := Button.new()
	made.text = text
	made.theme_type_variation = kind if kind != "Button" else ""
	made.custom_minimum_size.y = 44
	made.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	made.pressed.connect(func() -> void:
		shut()
		pressed.call()
	)
	column.add_child(made)
	return made


func shut() -> void:
	if is_queued_for_deletion():
		return
	hide()
	queue_free()
	if is_instance_valid(_back) and _back.is_visible_in_tree():
		_back.grab_focus()


func _pressed_beside(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		shut()


func _input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_cancel"):
		get_viewport().set_input_as_handled()
		shut()
