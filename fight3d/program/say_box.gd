extends PanelContainer
## The one place to type: a brass frame with cut corners that grows with the words. Enter sends
## them and Shift+Enter begins a new line.

signal sent(words: String)
signal turned(pages: float)  ## The story is to be moved by this many pages.
const Look := preload("res://program/look.gd")
const Icons := preload("res://program/icons.gd")
const HIGH := 54
const MOST := 0.22  ## Of the window's height.

var field := TextEdit.new()
var send := Button.new()


func _init() -> void:
	custom_minimum_size.y = HIGH
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	add_child(row)
	var quill := TextureRect.new()
	quill.texture = Icons.of("quill")
	quill.modulate = Look.BRASS
	quill.stretch_mode = TextureRect.STRETCH_KEEP_CENTERED
	row.add_child(quill)
	field.placeholder_text = "What do you do?"
	field.accessibility_name = "What do you do?"
	field.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	field.tab_input_mode = false
	field.context_menu_enabled = true
	field.size_flags_horizontal = SIZE_EXPAND_FILL
	field.size_flags_vertical = SIZE_SHRINK_CENTER
	field.gui_input.connect(_typed)
	field.text_changed.connect(_fit)
	field.resized.connect(_fit, CONNECT_DEFERRED)  # the words are wrapped to the new width by then
	field.focus_entered.connect(_frame.bind(true))
	field.focus_exited.connect(_frame.bind(false))
	for part: String in ["grabber", "grabber_highlight", "grabber_pressed", "scroll"]:
		field.get_v_scroll_bar().add_theme_stylebox_override(part, Look.bar(Color.TRANSPARENT if part == "scroll" else Look.RULE, 2))
	row.add_child(field)
	send.theme_type_variation = "PlainButton"
	send.icon = Icons.of("send")
	send.accessibility_name = "Send turn"
	send.tooltip_text = "Send turn (Enter)"
	send.custom_minimum_size = Vector2(44, 44)
	send.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
	send.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	send.pressed.connect(_send)
	row.add_child(send)
	_frame(false)


func lock(locked: bool) -> void:
	field.editable = not locked
	send.disabled = locked
	modulate.a = 0.6 if locked else 1.0


## Puts words in the field, to be gone on with.
func fill(words: String) -> void:
	field.text = words
	field.set_caret_line(field.get_line_count() - 1)
	field.set_caret_column(field.get_line(field.get_line_count() - 1).length())
	_fit.call_deferred()


func _frame(lit: bool) -> void:
	var box := Look.plate(Look.CARD, Look.LIT if lit else Look.GOLD, 2 if lit else 1, 9)
	box.content_margin_left = 14
	box.content_margin_right = 5
	box.content_margin_top = 5
	box.content_margin_bottom = 5
	add_theme_stylebox_override("panel", box)


func _fit() -> void:
	var lines := field.get_total_visible_line_count()
	var high := field.get_line_height()
	var most := floori(get_viewport_rect().size.y * MOST / high) if is_inside_tree() else 1
	field.custom_minimum_size.y = high * clampi(lines, 1, maxi(most, 1))


func _send() -> void:
	field.grab_focus()
	if field.editable and field.text.strip_edges():
		sent.emit(field.text)


func _typed(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed):
		return
	match event.keycode:
		KEY_ENTER, KEY_KP_ENTER:
			if not event.shift_pressed and not field.has_ime_text():
				field.accept_event()
				if not event.echo:
					_send()
		KEY_PAGEUP, KEY_PAGEDOWN:
			field.accept_event()
			turned.emit(-0.8 if event.keycode == KEY_PAGEUP else 0.8)
