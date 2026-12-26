extends RefCounted
## The Binnacle (D-354) for Godot's controls: dark glass, thin brass lines and cut corners, from
## src/aigm/web/static/binnacle.css. Brass is yours, chosen or in focus; red is harm and foes.

const CANVAS := Color("0a1012")
const FACING := Color("131d20")
const CARD := Color("1d2629")
const GLASS := Color("090e10eb")
const EDGE := Color("4d412b")
const RULE := Color("7d6540")
const GOLD := Color("c79a58")
const BRASS := Color("f4cf8b")
const LIT := Color("ffe2a4")
const ON_BRASS := Color("14100a")
const INK := Color("f1ecdf")
const MUTED := Color("c6c0b0")
const BAD := Color("ff8068")

static var display: Font = load("res://program/fonts/Bellefair.woff2")
static var serif := _weight("Spectral", 500)
static var italic := _weight("Spectral-Italic", 500)


static func _weight(file: String, weight: int) -> Font:
	var font := FontVariation.new()
	font.base_font = load("res://program/fonts/%s.woff2" % file)
	font.variation_opentype = {TextServerManager.get_primary_interface().name_to_tag("wght"): weight}
	return font


## A flat box with its corners cut, as every plate, field and button has.
static func plate(fill: Color, edge: Color, wide := 1, cut := 8) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = fill
	box.border_color = edge
	box.set_border_width_all(wide)
	box.set_corner_radius_all(cut)
	box.corner_detail = 1
	box.content_margin_left = 16
	box.content_margin_right = 16
	box.content_margin_top = 8
	box.content_margin_bottom = 8
	return box


static func theme() -> Theme:
	var made := Theme.new()
	made.default_font = serif
	made.default_font_size = 17
	made.set_color("font_color", "Label", INK)

	var ring := plate(Color.TRANSPARENT, LIT, 2)
	ring.set_expand_margin_all(3)
	for kind: String in ["Button", "MainButton", "RowButton"]:
		# A row stands in a list that scrolls, and would lose a ring outside itself.
		made.set_stylebox("focus", kind, ring if kind != "RowButton" else plate(Color.TRANSPARENT, LIT, 2))
		made.set_font_size("font_size", kind, 17)
		if kind != "Button":
			made.set_type_variation(kind, "Button")
	_button(made, "Button", [CARD, RULE, INK], [CARD, LIT, INK])
	_button(made, "MainButton", [BRASS, BRASS, ON_BRASS], [LIT, LIT, ON_BRASS])
	_button(made, "RowButton", [FACING, RULE, INK], [CARD, LIT, INK])

	made.set_stylebox("normal", "LineEdit", plate(CARD, GOLD))
	made.set_stylebox("focus", "LineEdit", plate(Color.TRANSPARENT, LIT, 2))
	made.set_color("font_color", "LineEdit", INK)
	made.set_color("font_placeholder_color", "LineEdit", MUTED)
	made.set_color("caret_color", "LineEdit", BRASS)
	made.set_color("selection_color", "LineEdit", Color(GOLD, 0.45))
	made.set_font_size("font_size", "LineEdit", 18)

	for part: String in ["scroll", "scroll_focus"]:
		made.set_stylebox(part, "VScrollBar", _bar(Color.TRANSPARENT))
	made.set_stylebox("grabber", "VScrollBar", _bar(RULE))
	made.set_stylebox("grabber_highlight", "VScrollBar", _bar(GOLD))
	made.set_stylebox("grabber_pressed", "VScrollBar", _bar(LIT))
	return made


## ``usual`` and ``lit`` are each the fill, the edge and the words' colour.
static func _button(made: Theme, kind: String, usual: Array, lit: Array) -> void:
	made.set_stylebox("normal", kind, plate(usual[0], usual[1]))
	made.set_stylebox("hover", kind, plate(lit[0], lit[1]))
	made.set_stylebox("pressed", kind, plate(LIT, LIT))
	made.set_stylebox("disabled", kind, plate(usual[0].darkened(0.4), EDGE))
	made.set_color("font_color", kind, usual[2])
	made.set_color("font_focus_color", kind, usual[2])
	made.set_color("font_hover_color", kind, lit[2])
	made.set_color("font_pressed_color", kind, ON_BRASS)
	made.set_color("font_hover_pressed_color", kind, ON_BRASS)
	made.set_color("font_disabled_color", kind, MUTED)


static func _bar(colour: Color) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = colour
	box.content_margin_left = 4
	box.content_margin_right = 4
	return box


## One line or more of words.
static func words(text: String, size := 17, colour := INK, font: Font = null) -> Label:
	var label := Label.new()
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_font_size_override("font_size", size)
	label.add_theme_color_override("font_color", colour)
	if font:
		label.add_theme_font_override("font", font)
	return label
