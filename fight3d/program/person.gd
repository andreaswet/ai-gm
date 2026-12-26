extends Button
## Somebody in a brass oval, with what they have left below it. Foes stand in a broken red ring,
## and whoever is picked to act has a second, lit one.

const Look := preload("res://program/look.gd")
const Icons := preload("res://program/icons.gd")
const RESERVE := Color("2f5d7c")
const BAR := 20
const CORNERS := 48

var who: Dictionary
var oval := Vector2(80, 100)
var chosen := false:
	set(value):
		chosen = value
		queue_redraw()
var face: Texture2D:
	set(value):
		face = value
		queue_redraw()


func _init(person: Dictionary, wide: float) -> void:
	who = person
	fit(wide)
	theme_type_variation = "BareButton"
	mouse_default_cursor_shape = CURSOR_POINTING_HAND if who.get("acts", false) else CURSOR_ARROW
	accessibility_name = ", ".join([who.name, who.role] + _pools().map(func(p: Dictionary) -> String: return p.words))
	accessibility_description = ", ".join(who.get("ails", []))


func fit(wide: float) -> void:
	oval = Vector2(wide, wide * 1.25)
	custom_minimum_size = Vector2(wide, oval.y + (3 + BAR * _pools().size() if _pools() else 0))


func _pools() -> Array:
	return who.get("pools", [])


func _draw() -> void:
	var middle := oval / 2
	var ring := _around(middle, middle - Vector2.ONE)
	draw_colored_polygon(ring, Look.CARD)
	var grey: bool = who.get("down", false)
	if face:
		# The picture fills the oval, cut at the sides or a little above and mostly below.
		var picture := face.get_size()
		var part := oval / picture
		part = part / maxf(part.x, part.y)
		var from := (Vector2.ONE - part) * Vector2(0.5, 0.2)
		var uvs := PackedVector2Array()
		for point in ring:
			uvs.append(from + point / oval * part)
		draw_colored_polygon(ring, Color(0.45, 0.45, 0.45) if grey else Color.WHITE, uvs, face)
	else:
		var letter: String = who.get("mark", "")  # in a fight, as on the flat board
		if not letter:
			letter = who.name.left(1).to_upper()
		var size := int(oval.x * 0.48)
		var wide := Look.display.get_string_size(letter, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
		var ink := Look.BAD if who.foe else Look.MUTED if grey else Look.BRASS
		draw_string(Look.display, Vector2(middle.x - wide / 2, middle.y + size * 0.32), letter, HORIZONTAL_ALIGNMENT_LEFT, -1, size, ink)
	if who.foe:
		for n in range(0, CORNERS, 3):
			draw_polyline(PackedVector2Array([ring[n], ring[n + 1], ring[(n + 2) % CORNERS]]), Look.BAD, 2.0, true)
	else:
		draw_polyline(ring + PackedVector2Array([ring[0]]), Look.GOLD, 2.0, true)
	if chosen or has_focus():
		var lit := _around(middle, middle + Vector2.ONE * 3)
		lit.append(lit[0])
		draw_polyline(lit, Look.LIT, 3.0 if chosen else 2.0, true)
	if who.get("ails", []):
		var at := Vector2(oval.x - 8, 12)
		draw_circle(at, 14, Look.CANVAS, true, -1, true)
		draw_circle(at, 14, Look.BAD, false, 1.5, true)
		draw_texture_rect(Icons.of("harm", 18), Rect2(at - Vector2(9, 9), Vector2(18, 18)), false, Look.BAD)
	var top := oval.y + 3
	for pool: Dictionary in _pools():
		_bar(Rect2(0, top, oval.x, BAR), pool)
		top += BAR


func _bar(room: Rect2, pool: Dictionary) -> void:
	draw_rect(room, Look.WELL)
	var left := room
	left.size.x *= clampf(pool.now / maxf(pool.most, 1), 0, 1)
	draw_rect(left, Look.HEALTH if pool.label == "HP" else RESERVE)
	draw_rect(room.grow(-0.75), Look.GOLD, false, 1.5)
	var size := 14
	var words: String = pool.words
	var wide := Look.strong.get_string_size(words, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if wide > room.size.x - 2:
		size = 13
		wide = Look.strong.get_string_size(words, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if wide > room.size.x - 2:  # the numbers are what must be read
		words = words.trim_suffix(" " + pool.label)
		wide = Look.strong.get_string_size(words, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var at := Vector2(room.get_center().x - wide / 2, room.end.y - 6)
	draw_string_outline(Look.strong, at, words, HORIZONTAL_ALIGNMENT_LEFT, -1, size, 4, Color(0, 0, 0, 0.8))
	draw_string(Look.strong, at, words, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color.WHITE)


func _around(middle: Vector2, radius: Vector2) -> PackedVector2Array:
	var points := PackedVector2Array()
	for n in CORNERS:
		points.append(middle + Vector2.from_angle(TAU * n / CORNERS) * radius)
	return points
