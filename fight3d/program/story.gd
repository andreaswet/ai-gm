extends VBoxContainer
## The story as today's page tells it: the player's words in brass, how it went beside its die,
## then what the game master says. Only the newest turn has full ink and the large first letter.

const Look := preload("res://program/look.gd")
const SIZE := 19
const LINE := 28  ## From one line of prose to the next.
const LETTER := 70  ## The size of the large first letter, which is two lines high.
const DIE := Vector2(32, 34)
const NOT_PLAYED := "Not played this turn. Send it on its own if you still want it."

var program: Node
var _older := Look.INK.lerp(Look.CANVAS, 0.16)
var _pending: Control


func _init() -> void:
	add_theme_constant_override("separation", 0)


## Fills in what the server told, and returns the block that is new: the last turn, or what the
## player asked.
func tell(told: Dictionary) -> Control:
	if told.look:
		_add(self, _plain(told.look, 17, Look.MUTED, Look.italic), 0)
	if told.opening:
		_prose(self, [[told.opening, ""]], not told.turns, 16 if told.look else 0, _older if told.turns else Look.INK)
	_sailed(self, told.sailed)
	var newest: Control = self
	for turn: Dictionary in told.turns:
		var block := _block(20)
		newest = block
		_turn(block, turn, turn == told.turns[-1])
	for note: String in told.notes:
		_add(self, _plain(note, 16, Look.MUTED), 12)
	if told.asked:
		newest = _asked(told.asked)
	if told.finds:
		_finds(told.finds)
	newest.accessibility_live = DisplayServer.LIVE_POLITE
	return newest


## The player's words, while the server works on them. With nothing they are taken away again.
func pend(words: String) -> Control:
	if _pending:
		_pending.queue_free()
		_pending = null
	if words:
		_pending = _block(20)
		_said(_pending, [[words, false]])
	return _pending


# -- one turn ------------------------------------------------------------------------------------


func _turn(block: Control, turn: Dictionary, newest: bool) -> void:
	if turn.steps:
		_steps(block, turn.steps)
	if turn.heading:
		_add(block, _plain(turn.heading, 15, Look.MUTED), 4)
	if turn.said:
		_said(block, turn.said)
	if turn.sentence:
		_add(block, _plain(turn.sentence, SIZE, Look.INK), 6)
	if turn.lines or turn.die:
		_result(block, turn)
	for item: String in turn.items:
		_add(block, _plain(item, 16, Look.MUTED), 4)
	if turn.arrival:
		_add(block, _plain(turn.arrival.title, 15, Look.MUTED), 10)
		_add(block, _plain(turn.arrival.look, 17, Look.MUTED, Look.italic), 2)
	var first := newest
	for part: Dictionary in turn.told:
		if part.speaker:
			_speech(block, part, newest)
		else:
			_prose(block, part.words, first, 10, Look.INK if newest else _older)
			first = false
	_sailed(block, turn.sailed)


func _said(block: Control, said: Array) -> void:
	var text := _rich(SIZE, 26, Look.BRASS, Look.italic)
	for piece: Array in said:
		if piece[1]:
			text.push_hint(NOT_PLAYED)
			text.push_color(Color(Look.BRASS, 0.55))
			text.mouse_filter = MOUSE_FILTER_PASS
		text.add_text(piece[0])
		if piece[1]:
			text.pop()
			text.pop()
	_add(block, text, 0)


func _prose(block: Control, words: Array, large := false, above := 10, colour := Look.INK) -> void:
	var text := _rich(SIZE, LINE, colour)
	var pieces := words.duplicate(true)
	if large and pieces and pieces[0][0].length() > 1:
		# A quotation mark stands with the letter it opens.
		var letter := RegEx.create_from_string("^[^\\p{L}\\p{N}]{0,2}\\p{L}").search(pieces[0][0])
		if letter:
			var room := Rect2(0, -9, 8, -22)
			text.push_dropcap(letter.get_string(), Look.display, LETTER, room, Look.BRASS)
			pieces[0][0] = pieces[0][0].substr(letter.get_end()).lstrip(" ")
	_write(text, pieces)
	_add(block, text, above)


func _speech(block: Control, part: Dictionary, newest: bool) -> void:
	var beside := PanelContainer.new()
	var line := StyleBoxFlat.new()
	line.bg_color = Color.TRANSPARENT
	line.border_color = Look.GOLD
	line.border_width_left = 2
	line.content_margin_left = 14
	beside.add_theme_stylebox_override("panel", line)
	var words := VBoxContainer.new()
	words.add_theme_constant_override("separation", 0)
	var who := _rich(16, 24, Look.BRASS)
	who.add_text(part.speaker)
	if part.manner:
		who.push_color(Look.MUTED)
		who.push_font(Look.italic)
		who.add_text(" – " + part.manner)
	words.add_child(who)
	var speech := _rich(SIZE, LINE, Look.INK if newest else _older)
	_write(speech, part.words)
	words.add_child(speech)
	beside.add_child(words)
	_add(block, beside, 10)


## How it went: the total on a six-sided plate, and the lines beside it.
func _result(block: Control, turn: Dictionary) -> void:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	if turn.die:
		row.add_child(_die(turn.die))
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 0)
	lines.size_flags_horizontal = SIZE_EXPAND_FILL
	lines.size_flags_vertical = SIZE_SHRINK_CENTER
	for line: Array in turn.lines:
		var text := _rich(16, 23, Look.INK)
		_write(text, line)
		lines.add_child(text)
	row.add_child(lines)
	_add(block, row, 6)


func _die(total: String) -> Control:
	var die := Label.new()
	die.text = total
	die.accessibility_name = "Rolled " + total
	die.custom_minimum_size = DIE
	die.size_flags_vertical = SIZE_SHRINK_BEGIN
	die.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	die.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	die.add_theme_font_override("font", Look.display)
	die.add_theme_font_size_override("font_size", 21)
	die.add_theme_color_override("font_color", Look.ON_BRASS)
	die.add_theme_stylebox_override("normal", StyleBoxEmpty.new())
	var plate := Polygon2D.new()
	plate.color = Look.BRASS
	plate.antialiased = true
	plate.show_behind_parent = true
	plate.scale = DIE
	plate.polygon = [Vector2(0.5, 0), Vector2(1, 0.25), Vector2(1, 0.75), Vector2(0.5, 1), Vector2(0, 0.75), Vector2(0, 0.25)]
	die.add_child(plate)
	return die


## What led to a turn that the game master told as one, folded until it is asked for.
func _steps(block: Control, steps: Array) -> void:
	var opens := Button.new()
	opens.text = "Step by step (%d)" % steps.size()
	opens.toggle_mode = true
	opens.theme_type_variation = "PlainButton"
	opens.size_flags_horizontal = SIZE_SHRINK_BEGIN
	_add(block, opens, 0)
	var inside := VBoxContainer.new()
	inside.add_theme_constant_override("separation", 0)
	for step: Dictionary in steps:
		_turn(inside, step, false)
	inside.hide()
	opens.toggled.connect(func(open: bool) -> void: inside.visible = open)
	_add(block, inside, 0)


func _sailed(block: Control, legs: Array) -> void:
	for leg: String in legs:
		_add(block, _plain(leg, 17, Look.MUTED, Look.italic), 8)


# -- under the newest turn -----------------------------------------------------------------------


func _asked(asked: Array) -> Control:
	var card := _card()
	_add(card, _plain("You asked the GM", 15, Look.MUTED), 0)
	_add(card, _plain(asked[0], SIZE, Look.BRASS, Look.italic), 2)
	_prose(card, [[asked[1], ""]], false, 6)
	return card


func _finds(finds: Dictionary) -> void:
	var card := _card()
	for find: Dictionary in finds.specials:
		_add(card, _plain(find.title, 24, Look.BRASS, Look.display), 0)
		for line: String in find.lines:
			_add(card, _plain(line, 16, Look.INK), 2)
		_acts(card, [find.act])
	for line: String in finds.lines:
		_add(card, _plain(line, 17, Look.INK), 8 if finds.specials else 0)
	_acts(card, finds.acts)


func _acts(card: Control, acts: Array) -> void:
	if not acts:
		return
	var row := HFlowContainer.new()
	row.add_theme_constant_override("h_separation", 8)
	row.add_theme_constant_override("v_separation", 8)
	for act: Dictionary in acts:
		var take := Button.new()
		take.text = act.words
		take.custom_minimum_size.y = 44
		take.pressed.connect(program.go.bind(act.path, act.fields, program.server.TURN))
		row.add_child(take)
	_add(card, row, 8)


# -- pieces --------------------------------------------------------------------------------------


func _block(above: int) -> VBoxContainer:
	var block := VBoxContainer.new()
	block.add_theme_constant_override("separation", 0)
	_add(self, block, above)
	return block


func _card() -> VBoxContainer:
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", Look.plate(Look.FACING, Look.RULE))
	var inside := VBoxContainer.new()
	inside.add_theme_constant_override("separation", 0)
	card.add_child(inside)
	_add(self, card, 16)
	return inside


## ``what`` below the rest of ``block``, with room above it unless it stands first.
func _add(block: Control, what: Control, above: int) -> void:
	if above and block.get_child_count():
		var room := Control.new()
		room.custom_minimum_size.y = above
		block.add_child(room)
	block.add_child(what)


func _plain(text: String, size: int, colour: Color, font: Font = null) -> Label:
	var label := Look.words(text, size, colour, font)
	label.add_theme_constant_override("line_spacing", 0)
	return label


func _rich(size: int, line: int, colour: Color, font := Look.serif) -> RichTextLabel:
	var text := RichTextLabel.new()
	text.fit_content = true
	text.scroll_active = false
	text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	text.mouse_filter = MOUSE_FILTER_IGNORE
	text.add_theme_font_override("normal_font", font)
	text.add_theme_font_size_override("normal_font_size", size)
	text.add_theme_color_override("default_color", colour)
	text.add_theme_constant_override("line_separation", line - roundi(font.get_height(size)))
	return text


## ``pieces`` are words, each with how they are written (src/aigm/web/program.py).
func _write(text: RichTextLabel, pieces: Array) -> void:
	for piece: Array in pieces:
		var pushed := true
		match piece[1]:
			"strong":
				text.push_font(Look.strong)
			"em":
				text.push_font(Look.italic)
			"muted":
				text.push_color(Look.MUTED)
			"harm":
				text.push_color(Look.BAD)
			_:
				pushed = false
		text.add_text(piece[0])
		if pushed:
			text.pop()
