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
const WELL := Color("1a1210")  ## Behind what is left of a health bar.
const HEALTH := Color("a22f1e")
## The outline of a die, as parts of its size.
const DIE: PackedVector2Array = [Vector2(0.5, 0), Vector2(1, 0.25), Vector2(1, 0.75), Vector2(0.5, 1), Vector2(0, 0.75), Vector2(0, 0.25)]

static var display: Font = load("res://program/fonts/Bellefair.woff2")
static var serif := _weight("Spectral", 500)
static var strong := _weight("Spectral", 600)
static var italic := _weight("Spectral-Italic", 500)


## Dark ground behind a screen, a little lighter towards its middle.
static func ground() -> TextureRect:
	var shade := GradientTexture2D.new()
	shade.fill = GradientTexture2D.FILL_RADIAL
	shade.fill_from = Vector2(0.4, 0.3)
	shade.fill_to = Vector2(1.2, 1.1)
	shade.gradient = Gradient.new()
	shade.gradient.colors = PackedColorArray([FACING, CANVAS])
	var made := TextureRect.new()
	made.texture = shade
	made.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	made.mouse_filter = Control.MOUSE_FILTER_IGNORE
	made.set_anchors_preset(Control.PRESET_FULL_RECT)
	return made


## A band of colour that fades out downwards, or upwards.
static func fade(colour: Color, high: int, up := false) -> TextureRect:
	var shade := GradientTexture2D.new()
	shade.width = 4
	shade.height = 64
	shade.fill_from = Vector2(0, 1 if up else 0)
	shade.fill_to = Vector2(0, 0 if up else 1)
	shade.gradient = Gradient.new()
	shade.gradient.colors = PackedColorArray([colour, Color(colour, 0)])
	var made := TextureRect.new()
	made.texture = shade
	made.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	made.mouse_filter = Control.MOUSE_FILTER_IGNORE
	made.set_anchors_preset(Control.PRESET_BOTTOM_WIDE if up else Control.PRESET_TOP_WIDE)
	made.offset_top = -high if up else 0
	made.offset_bottom = 0 if up else high
	return made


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

	made.set_type_variation("ToolButton", "Button")
	_button(made, "ToolButton", [CANVAS, RULE, BRASS], [CARD, LIT, BRASS])
	for state: String in ["normal", "hover", "pressed", "disabled"]:
		made.get_stylebox(state, "ToolButton").set_content_margin_all(8)
	made.set_stylebox("focus", "ToolButton", ring)
	made.set_type_variation("ListButton", "Button")
	_button(made, "ListButton", [Color.TRANSPARENT, Color.TRANSPARENT, INK], [CARD, RULE, INK])
	made.set_stylebox("focus", "ListButton", plate(Color.TRANSPARENT, LIT, 2))
	made.set_stylebox("disabled", "ListButton", plate(Color.TRANSPARENT, Color.TRANSPARENT))

	# Words that can be pressed, and what draws itself.
	for kind: String in ["PlainButton", "BareButton"]:
		made.set_type_variation(kind, "Button")
		for state: String in ["normal", "hover", "pressed", "hover_pressed", "disabled", "focus"]:
			made.set_stylebox(state, kind, StyleBoxEmpty.new())
	made.set_stylebox("focus", "PlainButton", ring)
	for state: String in ["font_color", "font_focus_color", "icon_normal_color", "icon_focus_color"]:
		made.set_color(state, "PlainButton", BRASS)
	for state: String in ["font_hover_color", "font_pressed_color", "font_hover_pressed_color", "icon_hover_color", "icon_pressed_color"]:
		made.set_color(state, "PlainButton", LIT)
	made.set_color("font_disabled_color", "PlainButton", MUTED)
	made.set_font_size("font_size", "PlainButton", 17)

	made.set_stylebox("normal", "LineEdit", plate(CARD, GOLD))
	made.set_stylebox("focus", "LineEdit", plate(Color.TRANSPARENT, LIT, 2))
	made.set_color("font_color", "LineEdit", INK)
	made.set_color("font_placeholder_color", "LineEdit", MUTED)
	made.set_color("caret_color", "LineEdit", BRASS)
	made.set_color("selection_color", "LineEdit", Color(GOLD, 0.45))
	made.set_font_size("font_size", "LineEdit", 18)

	for state: String in ["normal", "focus", "read_only"]:
		made.set_stylebox(state, "TextEdit", StyleBoxEmpty.new())
	made.set_color("font_color", "TextEdit", INK)
	made.set_color("font_readonly_color", "TextEdit", INK)
	made.set_color("font_placeholder_color", "TextEdit", MUTED)
	made.set_color("caret_color", "TextEdit", BRASS)
	made.set_color("selection_color", "TextEdit", Color(GOLD, 0.45))
	made.set_font_size("font_size", "TextEdit", 18)
	made.set_constant("line_spacing", "TextEdit", -2)
	made.set_font("normal_font", "RichTextLabel", serif)
	made.set_font_size("normal_font_size", "RichTextLabel", 17)
	made.set_color("default_color", "RichTextLabel", INK)

	for part: String in ["scroll", "scroll_focus"]:
		made.set_stylebox(part, "VScrollBar", bar(Color.TRANSPARENT))
	made.set_stylebox("grabber", "VScrollBar", bar(RULE))
	made.set_stylebox("grabber_highlight", "VScrollBar", bar(GOLD))
	made.set_stylebox("grabber_pressed", "VScrollBar", bar(LIT))
	return made


## ``usual`` and ``lit`` are each the fill, the edge and the words' colour.
static func _button(made: Theme, kind: String, usual: Array, lit: Array) -> void:
	made.set_stylebox("normal", kind, plate(usual[0], usual[1]))
	made.set_stylebox("hover", kind, plate(lit[0], lit[1]))
	made.set_stylebox("pressed", kind, plate(LIT, LIT))
	made.set_stylebox("disabled", kind, plate(usual[0].darkened(0.4), EDGE))
	for state: String in ["icon_normal_color", "icon_focus_color"]:
		made.set_color(state, kind, usual[2])
	made.set_color("icon_hover_color", kind, lit[2])
	made.set_color("icon_pressed_color", kind, ON_BRASS)
	made.set_color("font_color", kind, usual[2])
	made.set_color("font_focus_color", kind, usual[2])
	made.set_color("font_hover_color", kind, lit[2])
	made.set_color("font_pressed_color", kind, ON_BRASS)
	made.set_color("font_hover_pressed_color", kind, ON_BRASS)
	made.set_color("font_disabled_color", kind, MUTED)


## A scroll bar's look, twice ``half`` wide.
static func bar(colour: Color, half := 4) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = colour
	box.content_margin_left = half
	box.content_margin_right = half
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
