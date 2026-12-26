extends Button
## The round button that ends the turn. The ring round it is how far whoever acts can still move, and
## its light part what the way that is pointed at would use.

const Look := preload("res://program/look.gd")
const WIDE := 88
const RING := 37.5

var uses := 0.0:
	set(value):
		uses = value
		queue_redraw()
var _moves: Variant  # {"now": ..., "most": ...}, or nothing when nobody counts them
var _words: PackedStringArray


func _init(end: Dictionary, moves: Variant) -> void:
	_moves = moves
	_words = end.words.split(" ")
	accessibility_name = ". ".join([end.words, end.line]).trim_suffix(". ")
	custom_minimum_size = Vector2(WIDE, WIDE)
	theme_type_variation = "BareButton"
	mouse_default_cursor_shape = CURSOR_POINTING_HAND


func _has_point(point: Vector2) -> bool:
	return point.distance_to(size / 2) <= WIDE / 2.0


func _draw() -> void:
	var middle := size / 2
	draw_circle(middle, 43, Look.CANVAS, true, -1, true)
	draw_circle(middle, 42.5, Look.GOLD, false, 1.2, true)
	if _moves and _moves.most:
		var part := func(from: float, to: float, colour: Color) -> void:
			if to > from:
				draw_arc(middle, RING, -PI / 2 + TAU * from / _moves.most, -PI / 2 + TAU * to / _moves.most, 64, colour, 6, true)
		part.call(0, _moves.most, Look.EDGE)
		part.call(0, _moves.now, Look.BRASS)
		part.call(_moves.now - uses, _moves.now, Look.INK)
	draw_circle(middle, 32.5, Look.BRASS if is_pressed() else Look.CARD if is_hovered() else Look.CANVAS, true, -1, true)
	draw_circle(middle, 32.5, Look.GOLD, false, 1, true)
	if has_focus(true):
		draw_circle(middle, 46, Look.LIT, false, 2, true)
	var top := middle.y + 7 - 10 * (_words.size() - 1)
	for word in _words:
		draw_string(Look.display, Vector2(middle.x - 32, top), word, HORIZONTAL_ALIGNMENT_CENTER, 64, 21, Look.ON_BRASS if is_pressed() else Look.INK)
		top += 20
