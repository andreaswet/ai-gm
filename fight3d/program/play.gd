extends Control
## The play screen (D-354): the world with the party over it, and the story with the field to
## write in on a pane of dark glass at its right side. The pane folds away, and the field stays.

const Look := preload("res://program/look.gd")
const Icons := preload("res://program/icons.gd")
const Over := preload("res://program/over.gd")
const Person := preload("res://program/person.gd")
const SayBox := preload("res://program/say_box.gd")
const Story := preload("res://program/story.gd")

const EDGE := Vector2(22, 19)  ## From the window's edge to what stands on the world.
const HERE_SHOWN := 8  ## Bystanders who are drawn before the rest go in a list.
const ZOOM := 1.7  ## The map is larger than its frame, so that no edge of it shows.
const SLIDE := 0.45

static var _folded := false
static var _read := {}  ## The newest turn that has been read, for each campaign.

var program: Node
var told: Dictionary
var _actor := ""
var _open := 1.0  ## How much of the pane is out.
var _waiting := false
var _sending := ""
var _world := Control.new()
var _map := TextureRect.new()
var _spot := Control.new()
var _here := HBoxContainer.new()
var _party := HBoxContainer.new()
var _tools := HBoxContainer.new()
var _pane := Control.new()
var _sheet := Control.new()
var _inside := VBoxContainer.new()
var _scroll := ScrollContainer.new()
var _story := Story.new()
var _above: Control
var _below: Control
var _foot := VBoxContainer.new()
var _last := Look.words("", 18)
var _wrong := Look.words("", 16, Look.BAD)
var _acts := Look.words("", 16, Look.BRASS)
var _say := SayBox.new()
var _thinking := Look.words("", 16, Look.MUTED, Look.italic)
var _tab := Button.new()
var _menu := Button.new()
var _tip := PanelContainer.new()
var _over: Over


func _ready() -> void:
	_open = 0.0 if _folded else 1.0
	_actor = told.say.actor
	_last.text = _newest_words()
	_last.add_theme_constant_override("line_spacing", -1)
	_build_world()
	_build_pane()
	_build_tip()
	resized.connect(_lay)
	_foot.resized.connect(_lay)
	_party.minimum_size_changed.connect(_lay)
	_tools.minimum_size_changed.connect(_lay)
	_pick(_actor)
	_say.fill(told.say.typed)
	if told.error:
		say(told.error)
	_lay()
	_focus()
	_scroll.modulate.a = 0  # until it stands where it is to be read
	var newest := _story.tell(told)
	await get_tree().process_frame
	await get_tree().process_frame
	_show_from(newest)
	_scroll.modulate.a = 1
	_mark_read()
	if told.overfull:
		_one_at_a_time()


# -- what the program calls ----------------------------------------------------------------------


## While the server works, nothing can be sent twice, but the story can be read.
func wait() -> void:
	_waiting = true
	_wrong.hide()
	_thinking.text = "Thinking…"
	_lock(true)


## What went wrong, above the field, with the words that were sent back in it.
func say(words: String) -> void:
	_waiting = false
	_thinking.text = ""
	_lock(false)
	_story.pend("")
	if _sending:
		_say.fill(_sending)
		_sending = ""
		words = words.trim_suffix(" Try again.") + " Your words are still here."
	_wrong.text = words
	_wrong.visible = words != ""
	_focus()


## Asks if the campaign went on in the browser meanwhile, and shows it if so.
func look_again() -> void:
	if _waiting:
		return
	var now: Dictionary = await program.server.ask(told.path)
	if _waiting or not is_inside_tree() or now.page in ["lost", "failed", "elsewhere"]:
		return
	if now.page == "play":
		if _changing(now) == _changing(told):
			return
		now.say.typed = _say.field.text
		now.say.actor = _actor
	program.show_page(now)


## Everything but what each answer has of its own.
func _changing(page: Dictionary) -> Dictionary:
	var kept := page.duplicate()
	for own: String in ["csrf", "error", "say", "asked", "overfull"]:
		kept.erase(own)
	return kept


# -- the world -----------------------------------------------------------------------------------


func _build_world() -> void:
	_world.set_anchors_preset(PRESET_FULL_RECT)
	_world.clip_contents = true
	add_child(_world)
	_world.add_child(Look.ground())
	if told.world:
		_map.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		_map.modulate = Color(0.8, 0.8, 0.8)
		_map.mouse_filter = MOUSE_FILTER_IGNORE
		_world.add_child(_map)
		_world.add_child(Look.fade(Color("090e1066"), 144))
		_world.add_child(Look.fade(Color("090e10b3"), 340, true))
		if told.world.spot:
			_spot.draw.connect(_draw_spot)
			_world.add_child(_spot)
		_picture(told.world.picture, func(picture: Texture2D) -> void:
			_map.texture = picture
			_lay()
		)
	_here.add_theme_constant_override("separation", 16)
	_here.position = Vector2(EDGE.x, 14)
	_world.add_child(_here)
	for person: Dictionary in told.here.slice(0, HERE_SHOWN):
		_here.add_child(_person(person, 44, false))
	if told.here.size() > HERE_SHOWN:
		var more := Button.new()
		more.text = "More here (%d)" % (told.here.size() - HERE_SHOWN)
		more.size_flags_vertical = SIZE_SHRINK_CENTER
		more.custom_minimum_size.y = 44
		more.pressed.connect(_list_here)
		_here.add_child(more)
	_party.add_theme_constant_override("separation", 12)
	_world.add_child(_party)
	for hero: Dictionary in told.party:
		var shown := _person(hero, 80, true)
		shown.pressed.connect(_pick_or_drop.bind(hero))
		_party.add_child(shown)
	_tools.add_theme_constant_override("separation", 12)
	_world.add_child(_tools)
	if told.elsewhere:
		_unbuilt()
		return
	for tool: Dictionary in told.tools:
		var plate := Button.new()
		plate.theme_type_variation = "ToolButton"
		plate.icon = Icons.of(tool.icon, 30)
		plate.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		plate.custom_minimum_size = Vector2(58, 58)
		plate.accessibility_name = tool.words + ", in the browser"
		plate.mouse_default_cursor_shape = CURSOR_POINTING_HAND
		plate.pressed.connect(func() -> void:
			program.open_in_browser(tool.path)
			_focus()
		)
		_tells(plate, tool.words, "in the browser", true)
		_tools.add_child(plate)


func _person(person: Dictionary, wide: float, above: bool) -> Person:
	var shown := Person.new(person, wide)
	_tells(shown, person.name, ", ".join([person.role] + person.get("ails", [])).trim_prefix(", ").trim_suffix(", "), above)
	shown.pressed.connect(_focus)
	if person.face:
		_picture(person.face, func(picture: Texture2D) -> void: shown.face = picture)
	return shown


func _picture(path: String, use: Callable) -> void:
	var picture: Texture2D = await program.server.picture(path)
	if picture and is_inside_tree():
		use.call(picture)


## A part of the game that has no screen here yet. The story can still be read.
func _unbuilt() -> void:
	var middle := CenterContainer.new()
	middle.set_anchors_preset(PRESET_FULL_RECT)
	middle.mouse_filter = MOUSE_FILTER_IGNORE
	_world.add_child(middle)
	var glass := PanelContainer.new()
	var box := Look.plate(Look.GLASS, Look.GOLD, 1, 12)
	box.set_content_margin_all(28)
	glass.add_theme_stylebox_override("panel", box)
	middle.add_child(glass)
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", 16)
	column.custom_minimum_size.x = 384
	glass.add_child(column)
	var words := Look.words("This part is played in the browser for now.", 24, Look.BRASS, Look.display)
	words.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	column.add_child(words)
	var open := Button.new()
	open.text = "Open in the browser"
	open.theme_type_variation = "MainButton"
	open.custom_minimum_size.y = 44
	open.pressed.connect(program.open_in_browser.bind(told.path))
	column.add_child(open)
	open.grab_focus.call_deferred()


func _draw_spot() -> void:
	for ring: Array in [[11, Look.CANVAS], [8, Look.BRASS]]:
		var corners := PackedVector2Array()
		for way: Vector2 in [Vector2.UP, Vector2.RIGHT, Vector2.DOWN, Vector2.LEFT]:
			corners.append(way * ring[0])
		_spot.draw_colored_polygon(corners, ring[1])


func _list_here() -> void:
	_show_over(Over.new(384))
	_over.words("Who is here", 28, Look.BRASS, Look.display)
	var names := VBoxContainer.new()
	names.size_flags_horizontal = SIZE_EXPAND_FILL
	for person: Dictionary in told.here:
		names.add_child(Look.words(" · ".join([person.name, person.role]).trim_suffix(" · "), 17, Look.BAD if person.foe else Look.INK))
	var frame := ScrollContainer.new()
	frame.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	frame.custom_minimum_size.y = minf(size.y - 240, told.here.size() * 31)
	frame.add_child(names)
	_over.column.add_child(frame)
	_over.line("Close", _focus).grab_focus()


# -- who acts ------------------------------------------------------------------------------------


func _pick_or_drop(hero: Dictionary) -> void:
	if hero.acts and _choosing() and not _waiting:
		_pick("" if _actor == hero.id else hero.id)


func _choosing() -> bool:
	return told.party.filter(func(hero: Dictionary) -> bool: return hero.acts).size() > 1


## Whoever is picked acts in the next turn. With nobody picked it is whoever the words name.
func _pick(id: String) -> void:
	_actor = id
	var called := ""
	for shown: Person in _party.get_children():
		shown.chosen = id != "" and shown.who.id == id
		if shown.chosen:
			called = shown.who.name
	_acts.text = called + " acts" if called else ""
	_acts.visible = called != ""


# -- the pane ------------------------------------------------------------------------------------


func _build_pane() -> void:
	add_child(_pane)
	_sheet.draw.connect(_draw_sheet)
	_sheet.resized.connect(_sheet.queue_redraw)
	_pane.add_child(_sheet)
	_inside.set_anchors_preset(PRESET_FULL_RECT)
	_inside.add_theme_constant_override("separation", 0)
	_sheet.add_child(_inside)

	var head := _room(32, 19, 72, 13)
	var names := VBoxContainer.new()
	names.add_theme_constant_override("separation", 0)
	names.add_child(Look.words(told.title, 24, Look.BRASS, Look.display))
	names.add_child(Look.words(told.where, 16, Look.MUTED, Look.italic))
	if told.threat:
		names.add_child(Look.words(told.threat, 16, Look.BAD))
	head.add_child(names)
	_inside.add_child(head)

	var frame := Control.new()
	frame.size_flags_vertical = SIZE_EXPAND_FILL
	_inside.add_child(frame)
	_scroll.set_anchors_preset(PRESET_FULL_RECT)
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_RESERVE
	_scroll.follow_focus = true
	frame.add_child(_scroll)
	var page := _room(32, 8, 24, 16)
	page.size_flags_horizontal = SIZE_EXPAND_FILL
	page.size_flags_vertical = SIZE_EXPAND_FILL
	_story.program = program
	_story.alignment = BoxContainer.ALIGNMENT_END  # a short story stands by the field
	page.add_child(_story)
	_scroll.add_child(page)
	_above = Look.fade(Color(Look.GLASS, 1), 24)
	_below = Look.fade(Color(Look.GLASS, 1), 16, true)
	for shade: Control in [_above, _below]:
		shade.offset_left = 16
		shade.offset_right = -12
		frame.add_child(shade)
	_scroll.get_v_scroll_bar().value_changed.connect(_fade.unbind(1))
	_scroll.get_v_scroll_bar().changed.connect(_fade)

	_foot.add_theme_constant_override("separation", 4)
	_foot.set_anchors_preset(PRESET_BOTTOM_WIDE)
	_foot.grow_vertical = GROW_DIRECTION_BEGIN
	_foot.offset_left = 28
	_foot.offset_right = -28
	_pane.add_child(_foot)
	_build_foot()

	_tab.theme_type_variation = "BareButton"
	_tab.size = Vector2(28, 72)
	_tab.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	_tab.draw.connect(_draw_tab)
	_tab.pressed.connect(_fold)
	_pane.add_child(_tab)
	_menu.theme_type_variation = "PlainButton"
	_menu.icon = Icons.of("menu")
	_menu.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_menu.accessibility_name = "Menu"
	_menu.set_anchors_and_offsets_preset(PRESET_TOP_RIGHT)
	_menu.offset_left = -58
	_menu.offset_right = -14
	_menu.offset_top = 14
	_menu.offset_bottom = 58
	_menu.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	_menu.pressed.connect(_open_menu)
	add_child(_menu)


func _build_foot() -> void:
	_foot.draw.connect(_draw_foot)
	_foot.add_child(_last)
	_wrong.accessibility_live = DisplayServer.LIVE_ASSERTIVE
	_wrong.hide()
	_foot.add_child(_wrong)
	_foot.add_child(_acts)
	_say.sent.connect(_send)
	_say.turned.connect(func(pages: float) -> void: _scroll.scroll_vertical += int(pages * _scroll.size.y))
	_foot.add_child(_say)
	_say.visible = not told.elsewhere
	for line: Label in [_last, _wrong, _acts, _thinking]:  # in line with the story
		var beside := StyleBoxEmpty.new()
		beside.content_margin_left = 4
		line.add_theme_stylebox_override("normal", beside)
	_thinking.custom_minimum_size.y = 26
	_thinking.accessibility_live = DisplayServer.LIVE_POLITE
	_foot.add_child(_thinking)


func _room(left: int, top: int, right: int, bottom: int) -> MarginContainer:
	var made := MarginContainer.new()
	var sides := {"left": left, "top": top, "right": right, "bottom": bottom}
	for side: String in sides:
		made.add_theme_constant_override("margin_" + side, sides[side])
	return made


## Dark glass with a brass edge that is marked like a rule.
func _draw_sheet() -> void:
	var room := _sheet.size
	var dark := Color(0, 0, 0, 0.38)  # its shadow on the world
	var none := Color(dark, 0)
	_sheet.draw_polygon([Vector2(-36, 0), Vector2.ZERO, Vector2(0, room.y), Vector2(-36, room.y)], [none, dark, dark, none])
	_sheet.draw_rect(Rect2(Vector2.ZERO, room), Color(Look.GLASS, 0.94))
	_sheet.draw_rect(Rect2(0, 0, 1.5, room.y), Look.GOLD)
	for y in range(12, int(room.y), 12):
		_sheet.draw_rect(Rect2(0, y, 11 if (y - 12) % 60 == 0 else 5.5, 1), Look.GOLD)


## With the pane folded, the field and the words around it stand on glass of their own.
func _draw_foot() -> void:
	if _open == 0:
		var glass := Rect2(Vector2(-14, -10), _foot.size + Vector2(28, 20))
		_foot.draw_style_box(Look.plate(Look.GLASS, Look.RULE), glass)


func _draw_tab() -> void:
	var lit := _tab.is_hovered() or _tab.has_focus()
	_tab.draw_colored_polygon(PackedVector2Array([Vector2(28, 0), Vector2(0, 10), Vector2(0, 62), Vector2(28, 72)]), Look.GLASS)
	var way := 4 if _folded else -4
	var tip := PackedVector2Array([Vector2(14 + way, 29), Vector2(14 - way, 36), Vector2(14 + way, 43)])
	_tab.draw_polyline(tip, Look.LIT if lit else Look.BRASS, 1.6, true)
	if _folded and _read.get(told.name) != told.say.fields.after:
		_tab.draw_circle(Vector2(18, 8), 6, Look.CANVAS, true, -1, true)
		_tab.draw_circle(Vector2(18, 8), 4.5, Look.LIT, true, -1, true)


func _fade() -> void:
	var bar := _scroll.get_v_scroll_bar()
	_above.visible = bar.value > 1
	_below.visible = bar.value + bar.page < bar.max_value - 1


## The story from this block's first line on, or its end when that is shorter.
func _show_from(block: Control) -> void:
	if block != _story:
		_scroll.scroll_vertical = int(block.position.y) - 16
	_fade()


func _fold() -> void:
	_folded = not _folded
	_mark_read()
	_focus()
	_sheet.show()
	var time := 0.0 if DisplayServer.accessibility_should_reduce_animation() == 1 else SLIDE
	var slide := create_tween().set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN_OUT)
	slide.tween_method(func(out: float) -> void:
		_open = out
		_lay()
	, _open, 0.0 if _folded else 1.0, time)


func _mark_read() -> void:
	if not _folded:
		_read[told.name] = told.say.fields.after
	_tab.queue_redraw()


## How the newest turn went, or what was last said, for the glass above the field.
func _newest_words() -> String:
	if not told.turns:
		return told.opening
	var turn: Dictionary = told.turns[-1]
	var parts := []
	if turn.sentence:
		parts.append(turn.sentence)
	elif turn.lines:
		parts.append("".join(turn.lines[0].map(func(piece: Array) -> String: return piece[0])))
	if turn.told:
		var words := "".join(turn.told[-1].words.map(func(piece: Array) -> String: return piece[0]))
		var last := RegEx.create_from_string("(?s)[.!?…][\"”’]?\\s+(\\S[^.!?…]*[.!?…]+[\"”’]?)\\s*$").search(words)
		parts.append(last.get_string(1) if last else words)
	return "\n".join(parts)


# -- what is sent --------------------------------------------------------------------------------


func _send(words: String) -> void:
	var fields: Dictionary = told.say.fields.duplicate()
	fields.action = words
	fields.actor = _actor
	_sending = words
	var block := _story.pend(words.strip_edges())
	_say.fill("")
	program.go(told.say.path, fields, program.server.TURN)
	await get_tree().process_frame
	await get_tree().process_frame
	if is_instance_valid(block):
		_show_from(block)


func _lock(locked: bool) -> void:
	_say.lock(locked)
	_tools.modulate.a = 0.6 if locked else 1.0
	for each: Button in _story.find_children("*", "Button", true, false):
		each.disabled = locked


func _focus() -> void:
	if _say.is_visible_in_tree():
		_say.field.grab_focus()


# -- what opens over it --------------------------------------------------------------------------


func _show_over(over: Over) -> void:
	_tip.hide()
	_over = over
	add_child(over)


func _open_menu() -> void:
	_show_over(Over.new(240, Vector2(-14 - 256, 72)))
	var lines: Array = []
	for item: Dictionary in told.menu:
		lines.append([item.words + " · in the browser", program.open_in_browser.bind(item.path), false])
	if told.undo:
		lines.append([told.undo.title, _ask_undo, true])
	lines.append(["All campaigns", program.go.bind("/"), true])
	lines.append(["Full screen", program.full_screen, false])
	lines.append(["Quit", get_tree().quit, false])
	for each: Array in lines:
		var line := _over.line(each[0], each[1], "ListButton")
		line.alignment = HORIZONTAL_ALIGNMENT_LEFT
		line.disabled = each[2] and _waiting
	_over.column.get_child(0).grab_focus()


func _ask_undo() -> void:
	_show_over(Over.new(448))
	_over.words(told.undo.title, 28, Look.BRASS, Look.display)
	_over.words(told.undo.means)
	_over.line(told.undo.act.words, _act.bind(told.undo.act))
	_over.line("Cancel", _focus).grab_focus()


func _one_at_a_time() -> void:
	_show_over(Over.new(448))
	_over.words("One thing at a time", 28, Look.BRASS, Look.display)
	if told.overfull.plays:
		_over.words("This turn: “%s”" % told.overfull.plays)
	_over.words("Left out: “%s”" % "”, “".join(told.overfull.later), 17, Look.MUTED)
	_over.line(told.overfull.act.words, _act.bind(told.overfull.act), "MainButton").grab_focus()
	_over.line("Edit my words", _focus)


func _act(act: Dictionary) -> void:
	program.go(act.path, act.fields, program.server.TURN)


# -- where everything stands ---------------------------------------------------------------------


func _lay() -> void:
	var wide := clampf(size.x * 0.29, 416, 544)
	_pane.position = Vector2(size.x - wide, 0)
	_pane.size = Vector2(wide, size.y)
	var slid := wide * (1 - _open)
	_sheet.position.x = slid
	_sheet.size = _pane.size
	_sheet.visible = _open > 0
	_inside.offset_bottom = -_foot.size.y - 8
	_last.visible = _open == 0
	_foot.queue_redraw()
	_menu.theme_type_variation = "ToolButton" if _open == 0 else "PlainButton"
	_tab.position = Vector2(slid - 28, size.y / 2 - 36)
	_tab.accessibility_name = "Show the story" if _folded else "Fold the story away"
	_world.offset_right = -wide * _open
	var room := Vector2(size.x - wide * _open, size.y)
	if _map.texture:
		var spot := Vector2(told.world.spot[0], told.world.spot[1]) / 100 if told.world.spot else Vector2(0.5, 0.5)
		var picture := _map.texture.get_size()
		_map.size = picture * maxf(room.x / picture.x, room.y / picture.y) * ZOOM
		_map.position = room * spot - _map.size * spot
		_spot.position = room * spot
	# The party keeps its corner, and the plates stand in the middle or as near it as there is room.
	var bar := _tools.get_combined_minimum_size()
	var heroes := _party.get_child_count()
	if heroes:
		var left := size.x - wide - 2 * EDGE.x - (bar.x + 24 if bar.x else 0.0)
		var each := clampf((left - 12 * (heroes - 1)) / heroes, 64, 80)
		for shown: Person in _party.get_children():
			shown.fit(each)
	var row := _party.get_combined_minimum_size()
	_party.size = row
	_party.position = Vector2(EDGE.x, room.y - EDGE.y - row.y)
	_tools.size = bar
	var ends := size.x - wide if _folded else room.x
	_tools.position = Vector2(clampf((ends - bar.x) / 2, EDGE.x + row.x + 24, ends), room.y - EDGE.y - bar.y)


# -- what is pointed at --------------------------------------------------------------------------


func _build_tip() -> void:
	_tip.add_theme_stylebox_override("panel", Look.plate(Look.GLASS, Color.TRANSPARENT, 0, 6))
	_tip.mouse_filter = MOUSE_FILTER_IGNORE
	_tip.accessibility_live = DisplayServer.LIVE_OFF
	_tip.hide()
	add_child(_tip)


func _tells(what: Control, words: String, more: String, above: bool) -> void:
	what.mouse_entered.connect(_show_tip.bind(what, words, more, above))
	what.focus_entered.connect(_show_tip.bind(what, words, more, above))
	what.mouse_exited.connect(_tip.hide)
	what.focus_exited.connect(_tip.hide)


func _show_tip(what: Control, words: String, more: String, above: bool) -> void:
	for old in _tip.get_children():
		_tip.remove_child(old)
		old.queue_free()
	var text := RichTextLabel.new()
	text.fit_content = true
	text.autowrap_mode = TextServer.AUTOWRAP_OFF
	text.mouse_filter = MOUSE_FILTER_IGNORE
	text.add_text(words)
	if more:
		text.push_color(Look.MUTED)
		text.push_font(Look.italic)
		text.add_text(" · " + more)
	_tip.add_child(text)
	_tip.reset_size()
	_tip.show()
	var at := what.get_global_rect()
	_tip.position = Vector2(at.position.x, at.position.y - _tip.size.y - 6 if above else at.end.y + 6)
	if what.get_parent() == _tools:
		_tip.position.x = at.get_center().x - _tip.size.x / 2
	_tip.position.x = clampf(_tip.position.x, 8, maxf(8, size.x - _tip.size.x - 8))
