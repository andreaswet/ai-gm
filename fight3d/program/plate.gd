extends Button
## One thing to do in the action bar of a fight: a picture with cut corners and the key that presses
## it. What can't be done now is grey and barred.

const Look := preload("res://program/look.gd")
const Icons := preload("res://program/icons.gd")
const WIDE := 58

var what: Dictionary  ## As src/aigm/web/program_fight.py tells it.
var number: int
var painted: Texture2D:
	set(value):
		painted = value
		queue_redraw()
var is_open := false:  ## Whether what it opens is open.
	set(value):
		is_open = value
		queue_redraw()


func _init(told: Dictionary, key: int) -> void:
	what = told
	number = key
	custom_minimum_size = Vector2(WIDE, WIDE)
	size_flags_vertical = SIZE_SHRINK_CENTER
	theme_type_variation = "BareButton"
	mouse_default_cursor_shape = CURSOR_POINTING_HAND if can() else CURSOR_ARROW
	accessibility_name = ". ".join([what.title, what.line, what.why].filter(func(part: String) -> bool: return part != ""))


## Whether there is something to press or to open.
func can() -> bool:
	return what.acts or what.get("page", "") != ""


func _draw() -> void:
	var lit := is_open or (can() and is_hovered()) or has_focus(true)
	var room := Rect2(Vector2.ZERO, size)
	draw_style_box(Look.plate(Look.CARD if lit else Look.CANVAS, Look.LIT if lit else Look.RULE if can() else Look.EDGE, 2 if lit else 1, 10), room)
	var ink := Look.BRASS if can() else Color(Look.MUTED, 0.45)
	if painted:
		var light := Color.WHITE if can() else Color(0.35, 0.35, 0.35)
		var corners := PackedVector2Array()
		var uvs := PackedVector2Array()
		for corner in [Vector2(9, 3), Vector2(WIDE - 9, 3), Vector2(WIDE - 3, 9), Vector2(WIDE - 3, WIDE - 9), Vector2(WIDE - 9, WIDE - 3), Vector2(9, WIDE - 3), Vector2(3, WIDE - 9), Vector2(3, 9)]:
			corners.append(corner)
			uvs.append((corner - Vector2(3, 3)) / (WIDE - 6))
		draw_colored_polygon(corners, light, uvs, painted)
	else:
		draw_texture_rect(Icons.of(what.icon, 30), Rect2(Vector2(14, 14), Vector2(30, 30)), false, ink)
	if not can():
		for bar in range(12, WIDE * 2 - 12, 8):
			var from := Vector2(maxf(4, bar - WIDE + 4), minf(bar, WIDE - 4))
			draw_line(from, Vector2(from.y, from.x), Color(Look.CANVAS, 0.8), 2)
	var spot := Rect2(WIDE - 21, WIDE - 20, 18, 17)
	draw_rect(spot, Look.GLASS)
	draw_string(Look.serif, spot.position + Vector2(0, 14), str(number), HORIZONTAL_ALIGNMENT_CENTER, spot.size.x, 14, Look.INK if can() else Look.MUTED)
