extends Node
## Plays the made-up fight that build.py puts in, over and over, and says how fast it is drawn, as
## /fight3d/test does in a browser. It answers the view's calls as JavaScript's window.fightHost
## does there.

signal closed

const Main := preload("res://main.tscn")
const FIGHT := "res://demo.json"
const LIGHTS := {KEY_1: "day", KEY_2: "dusk", KEY_3: "night"}
const LOADS := 3  ## Seconds that still load, so they don't count as slow.
const PICTURE_AFTER := 4  ## Seconds.

var picture := ""  ## Where to save what is seen, before the program stops.
var _view: Node3D = Main.instantiate()
var _fight: Dictionary
var _speed := Label.new()
var _seconds := 0
var _slowest := INF


func _ready() -> void:
	_fight = JSON.parse_string(FileAccess.get_file_as_string(FIGHT))
	_view.host = self
	add_child(_view)
	_show_words()
	_view._on_settle([JSON.stringify(_fight)])
	_view._on_over([true])
	_view._on_fit([0.0, 0.0, 1.0, 1.0])
	_again()


func done() -> void:
	await get_tree().create_timer(1.0).timeout
	_view._on_settle([JSON.stringify(_fight)])
	_again()


func rate(text: String) -> void:
	var now: Dictionary = JSON.parse_string(text)
	_seconds += 1
	if _seconds > LOADS:
		_slowest = minf(_slowest, now.frames)
	var size := get_window().size
	var lines := [RenderingServer.get_video_adapter_name(), "%d × %d" % [size.x, size.y]]
	lines.append("%d frames a second" % now.frames)
	if _slowest < INF:
		lines.append("slowest %d" % _slowest)
	_speed.text = "\n".join(lines)
	if picture and _seconds == PICTURE_AFTER:
		_save_picture()


# What a fight that nobody plays has no use for.
func point(_text: String) -> void:
	pass


func press(_text: String) -> void:
	pass


func act(_at: int) -> void:
	pass


func shot(_at: int) -> void:
	pass


func landed(_text: String) -> void:
	pass


func _again() -> void:
	_view._on_play.call_deferred([JSON.stringify(_fight)])


func _show_words() -> void:
	var over := CanvasLayer.new()
	add_child(over)
	var keys := Label.new()
	keys.text = "1 Day   2 Dusk   3 Night   F11 Full screen   Esc Close"
	for label: Label in [_speed, keys]:
		label.add_theme_font_size_override("font_size", 18)
		label.add_theme_color_override("font_outline_color", Color.BLACK)
		label.add_theme_constant_override("outline_size", 6)
		over.add_child(label)
	_speed.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT, Control.PRESET_MODE_MINSIZE, 16)
	keys.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_LEFT, Control.PRESET_MODE_MINSIZE, 16)


func _unhandled_key_input(event: InputEvent) -> void:
	if not event.is_pressed() or event.is_echo():
		return
	if LIGHTS.has(event.keycode):
		_fight.scene.light = LIGHTS[event.keycode]
		_view._light(_fight.scene.light)
	elif event.keycode == KEY_ESCAPE:
		closed.emit()


func _save_picture() -> void:
	await RenderingServer.frame_post_draw
	var saved := get_viewport().get_texture().get_image().save_png(picture)
	print("PICTURE %s, drawn with %s on %s" % [
		error_string(saved),
		RenderingServer.get_current_rendering_method(),
		RenderingServer.get_video_adapter_name(),
	])
	get_tree().quit(saved)
