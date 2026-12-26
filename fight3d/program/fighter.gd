extends "res://program/person.gd"
## Somebody's place in the turn order: a small oval with a bar for the health, and an arrow under
## whoever acts now.

const HIGHEST := 72.0  ## With the arrow.
const NOW := 0.6  ## How much is seen of one who has acted.


func _init(person: Dictionary, wide: float) -> void:
	super(person, wide)
	focus_mode = FOCUS_NONE  # a place to read, not to press
	chosen = who.now


func fit(wide: float) -> void:
	super(wide)
	custom_minimum_size.y = oval.y + 15


func _draw() -> void:
	self_modulate.a = 0.5 if who.down else NOW if who.acted and not chosen else 1.0
	super()
	if who.hp:
		var bar := Rect2(2, oval.y - 4, oval.x - 4, 6)
		draw_rect(bar, Look.WELL)
		draw_rect(Rect2(bar.position, bar.size * Vector2(clampf(who.hp[0] / maxf(who.hp[1], 1), 0, 1), 1)), Look.HEALTH)
		draw_rect(bar.grow(0.5), Look.GOLD, false, 1)
	if chosen:
		var tip := Vector2(oval.x / 2, oval.y + 4)
		draw_colored_polygon(PackedVector2Array([tip, tip + Vector2(8, 10), tip + Vector2(-8, 10)]), Look.LIT)
