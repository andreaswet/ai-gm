extends Node
## A land fight on the screen (D-259, D-394). It outlives the play screens that come and go over it:
## it keeps the 3D view, has it act out what the rules answered before the next screen is shown, and
## answers its calls, as window.fightHost does in a browser (src/aigm/web/static/fight3d.js).

signal acted  ## All that happened has been seen, or skipped.

const Look := preload("res://program/look.gd")
const Main := preload("res://main.tscn")
const Hud := preload("res://program/hud.gd")
const RISES := 0.9  ## Seconds that the number over a blow is seen.
const FADES := 0.24
const DIE := Vector2(104, 112)

var hud: Hud  ## What stands over the board now.
var model := ""  ## The address of the finished place it is fought in, or nothing.
var _view: Node3D = Main.instantiate()
var _data := {}  # the fight as it is shown
var _seen := []  # what a turn that waits for a choice has shown already
var _over := false
var _clear := Rect2(0, 0, 1, 1)  # the part of the window that no panel covers
var _acting := []  # what is being acted out, and nothing at other times
var _thrown := []
var _hp := {}  # health while it is acted out
var _is_close := false
var _above := CanvasLayer.new()
var _words := Control.new()
var _line := HBoxContainer.new()
var _doing := Look.words("", 18)
var _shot := Control.new()
var _damage := Look.words("", 162, Look.BAD, Look.display)
var _target := Look.words("", 18, Look.INK, Look.strong)
var _left := 0.0  # the target's health, as a part of all it can have
var _die := ""


func _init(place := "") -> void:
	model = place


func _ready() -> void:
	_view.host = self
	add_child(_view)
	add_child(_above)
	_words.theme = Look.theme()
	_words.set_anchors_preset(Control.PRESET_FULL_RECT)
	_words.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_above.add_child(_words)
	_build_line()
	_build_shot()


## Shows the fight as it stands, with this over it.
func settle(data: Dictionary, over: Hud) -> void:
	if _data.is_empty():
		_unseen(data)  # what happened before it was opened isn't acted out
	_data = data
	hud = over
	_view._on_settle([JSON.stringify(data)])


## Without a board any more, but still seen while the game master tells how it ended.
func settle_end(data: Dictionary) -> void:
	hud = null
	_view._on_settle([JSON.stringify(data)])


## The camera keeps the fight in this part of the window, given in fractions of it.
func fit(clear: Rect2) -> void:
	_clear = clear
	_view._on_fit([clear.position.x, clear.position.y, clear.end.x, clear.end.y])


## Rings round those who can be aimed at, or the squares that can be walked to.
func mark(targets: Array, square := "") -> void:
	_view._on_mark([JSON.stringify({"targets": targets, "square": square})])


## Acts out what the server answered, over the screen that sent it. That screen stays locked and is
## to be replaced by the next one.
func act_out(next: Dictionary, thrown: Array) -> void:
	var events := _unseen(next)
	if not events or not hud or DisplayServer.accessibility_should_reduce_animation() == 1:
		return
	_hp.clear()
	for one: Dictionary in next.figures + _data.figures:
		_hp[one.id] = one.hp
	_acting = events.duplicate(true)
	for at in _acting.size():
		_acting[at].shot = _is_big(at)
	_thrown = thrown
	hud.acts_out()
	_line.show()
	var played := next.duplicate()
	played.events = _acting
	_view._on_play.call_deferred([JSON.stringify(played)])
	await acted
	_acting = []
	_line.hide()


## What happened, less what was acted out while the same turn waited for a choice.
func _unseen(next: Dictionary) -> Array:
	var same := 0
	while same < mini(_seen.size(), next.events.size()) and next.events[same] == _seen[same]:
		same += 1
	_seen = next.events.filter(func(one: Dictionary) -> bool: return one.turn > next.turn)
	return next.events.slice(same)


## A close shot is for a blow that fells its target or takes half of all its health.
func _is_big(at: int) -> bool:
	var blow: Dictionary = _acting[at]
	if blow["do"] != "attack" or not blow.hit:
		return false
	for after: Dictionary in _acting.slice(at + 1):
		if after["do"] == "attack":
			break
		if after["do"] == "fall" and after.who == blow.target and after.how != "prone":
			return true
	return _hp.get(blow.target) != null and blow.damage * 2 >= _hp[blow.target][1]


func _figure(id: String) -> Dictionary:
	for one: Dictionary in _data.figures:
		if one.id == id:
			return one
	return {}


# -- what the view calls -------------------------------------------------------------------------


func point(text: String) -> void:
	if hud:
		hud.point(JSON.parse_string(text) if text else {})


func press(text: String) -> void:
	if hud:
		hud.press(JSON.parse_string(text))


## Who moves now. A thing that happens by itself has nobody.
func act(at: int) -> void:
	var who: String = _acting[at].get("who", "")
	if not who and at + 1 < _acting.size():
		who = _acting[at + 1].get("who", "")
	if not who:
		return
	var one := _figure(who)
	_doing.text = one.name + " acts…" if one.get("party") else "The foes act…"
	hud.light(who)


## The camera goes close to a blow, or back with -1. Only the die, the damage and the target's
## health stand over it then.
func shot(at: int) -> void:
	_is_close = at >= 0
	_line.visible = not _is_close and _acting != []
	_shot.visible = _is_close
	hud.fades(_is_close)
	if not _is_close:
		return
	_damage.text = ""
	# The die is known for the hero's own first blow only.
	var first := _acting.find_custom(func(one: Dictionary) -> bool: return one["do"] == "attack" and one.who == _data.actor)
	_die = "%d" % _thrown[1] if _thrown and at == first else ""
	_show_health(_acting[at].target)


func landed(text: String) -> void:
	var told: Dictionary = JSON.parse_string(text)
	var blow: Dictionary = _acting[told.at]
	var id: String = blow.target if blow.has("target") else blow.who
	var hurt := int(blow.get("damage", 0))
	if _hp.get(id):
		_hp[id] = [maxi(0, _hp[id][0] - hurt), _hp[id][1]]
	if blow.shot:
		_damage.text = str(hurt)
		_show_health(id)
	else:
		var says := "−%d" % hurt if hurt else "No damage" if blow.get("hit") else "Miss"
		_float(says, Look.BAD if hurt else Look.INK, Vector2(told.x, told.y) * _words.size)


func done() -> void:
	hud.fades(false)
	acted.emit()


func rate(_text: String) -> void:
	pass


# -- the mouse and the keys while it is acted out ------------------------------------------------


func _process(_delta: float) -> void:
	var over := get_viewport().gui_get_hovered_control() == null
	if over != _over:
		_over = over
		_view._on_over([over])


func _input(event: InputEvent) -> void:
	if not _acting:
		return
	var is_key: bool = event is InputEventKey and event.keycode in [KEY_ESCAPE, KEY_SPACE, KEY_ENTER, KEY_KP_ENTER]
	var is_press: bool = event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and _is_close
	if not is_key and not is_press:
		return
	get_viewport().set_input_as_handled()
	if event.is_pressed() and not event.is_echo():
		if _is_close:
			_view._on_hurry([])
		else:
			_view._on_skip([])


# -- the words over it ---------------------------------------------------------------------------


func _build_line() -> void:
	_line.add_theme_constant_override("separation", 16)
	_line.hide()
	_line.resized.connect(_place_line)
	_words.resized.connect(_place_line)
	_line.draw.connect(func() -> void:
		_line.draw_style_box(Look.plate(Look.GLASS, Look.RULE), Rect2(Vector2(-20, -8), _line.size + Vector2(28, 16)))
	)
	_words.add_child(_line)
	_doing.autowrap_mode = TextServer.AUTOWRAP_OFF
	_doing.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_line.add_child(_doing)
	var skip := Button.new()
	skip.text = "Skip"
	skip.custom_minimum_size.y = 44
	skip.focus_mode = Control.FOCUS_NONE  # Esc, Space and Enter do the same
	skip.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	skip.pressed.connect(func() -> void: _view._on_skip([]))
	_line.add_child(skip)


## In the middle of the part that no panel covers, where the action bar stands at other times.
func _place_line() -> void:
	_line.reset_size()
	var middle := _clear.get_center().x * _words.size.x
	_line.position = Vector2(middle - _line.size.x / 2, _words.size.y - 36 - _line.size.y)
	_line.queue_redraw()


func _build_shot() -> void:
	_shot.set_anchors_preset(Control.PRESET_FULL_RECT)
	_shot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_shot.hide()
	_words.add_child(_shot)
	for label: Label in [_damage, _target]:
		label.autowrap_mode = TextServer.AUTOWRAP_OFF
		label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		label.set_anchors_preset(Control.PRESET_TOP_WIDE)
		_outline(label)
		_shot.add_child(label)
	_shot.resized.connect(func() -> void:
		_target.position.y = _shot.size.y * 0.13
		_damage.add_theme_font_size_override("font_size", int(clampf(_shot.size.y * 0.18, 96, 208)))
		_damage.position.y = _shot.size.y * 0.2
	)
	_shot.draw.connect(_draw_shot)


func _show_health(id: String) -> void:
	var now: Variant = _hp.get(id)
	var called: String = _figure(id).get("name", "")
	_target.text = "%s · %d / %d HP" % [called, now[0], now[1]] if now else called
	_left = float(now[0]) / now[1] if now else 0.0
	_shot.queue_redraw()


## The bar under the target's name, and the die at the foot of the window.
func _draw_shot() -> void:
	var middle := _shot.size.x / 2
	var bar := Rect2(middle - 144, _shot.size.y * 0.13 + 32, 288, 13)
	_shot.draw_rect(bar, Look.WELL)
	_shot.draw_rect(Rect2(bar.position, bar.size * Vector2(_left, 1)), Look.HEALTH)
	_shot.draw_rect(bar.grow(1), Look.GOLD, false, 1.5)
	if not _die:
		return
	var at := Vector2(middle - DIE.x / 2, _shot.size.y * 0.94 - DIE.y - 26)
	var corners := PackedVector2Array()
	for corner: Vector2 in Look.DIE:
		corners.append(at + corner * DIE)
	_shot.draw_colored_polygon(corners, Look.BRASS)
	var wide := Look.display.get_string_size(_die, HORIZONTAL_ALIGNMENT_LEFT, -1, 64).x
	_shot.draw_string(Look.display, at + Vector2((DIE.x - wide) / 2, 76), _die, HORIZONTAL_ALIGNMENT_LEFT, -1, 64, Look.ON_BRASS)
	var sides := "d%d" % _thrown[0]
	var foot := Vector2(middle - 30, at.y + DIE.y + 22)
	_shot.draw_string_outline(Look.strong, foot, sides, HORIZONTAL_ALIGNMENT_CENTER, 60, 18, 6, Color(0, 0, 0, 0.8))
	_shot.draw_string(Look.strong, foot, sides, HORIZONTAL_ALIGNMENT_CENTER, 60, 18, Look.INK)


## What a blow did rises over its target and is gone.
func _float(says: String, colour: Color, at: Vector2) -> void:
	var label := Look.words(says, 42, colour, Look.display)
	label.autowrap_mode = TextServer.AUTOWRAP_OFF
	_outline(label)
	_words.add_child(label)
	label.position = at - Vector2(label.get_combined_minimum_size().x / 2, label.get_combined_minimum_size().y)
	var rise := create_tween().set_parallel()
	rise.tween_property(label, "position:y", label.position.y - 35, RISES).set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_QUAD)
	rise.tween_property(label, "modulate:a", 0.0, RISES * 0.3).set_delay(RISES * 0.7)
	rise.chain().tween_callback(label.queue_free)


func _outline(label: Label) -> void:
	label.add_theme_color_override("font_outline_color", Color(0.02, 0.03, 0.04, 0.85))
	label.add_theme_constant_override("outline_size", 8)
