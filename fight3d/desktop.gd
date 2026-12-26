extends RefCounted
## What stands in for the web page when the view runs as a program of its own (D-394). For now it
## plays the made-up fight that build.py puts in, over and over, and says how fast it is drawn.
## It answers the same calls as JavaScript's window.fightHost.
##
## `-- picture=FILE` saves what is seen after a few seconds and stops: build checks use it.

const FIGHT := "res://demo.json"
const LIGHTS := {KEY_1: "day", KEY_2: "dusk", KEY_3: "night"}
const LOADS := 3  ## Seconds that still load, so they don't count as slow.
const PICTURE_AFTER := 4  ## Seconds.

var _view: Node3D
var _fight: Dictionary
var _speed := Label.new()
var _seconds := 0
var _slowest := INF
var _picture := ""


func _init(view: Node3D) -> void:
	_view = view
	for given in OS.get_cmdline_user_args():
		if given.begins_with("picture="):
			_picture = given.trim_prefix("picture=")


## The view is there, so the fight can begin.
func ready() -> void:
	if not FileAccess.file_exists(FIGHT):
		return  # the project is run by hand, for a test scene of its own
	_fight = JSON.parse_string(FileAccess.get_file_as_string(FIGHT))
	_show_words()
	_view.get_window().window_input.connect(_on_key)
	_view._on_settle([JSON.stringify(_fight)])
	_view._on_over([true])
	_view._on_fit([0.0, 0.0, 1.0, 1.0])
	_again()


func done() -> void:
	await _view.get_tree().create_timer(1.0).timeout
	_view._on_settle([JSON.stringify(_fight)])
	_again()


func rate(text: String) -> void:
	var now: Dictionary = JSON.parse_string(text)
	_seconds += 1
	if _seconds > LOADS:
		_slowest = minf(_slowest, now.frames)
	var size := _view.get_window().size
	var lines := [RenderingServer.get_video_adapter_name(), "%d × %d" % [size.x, size.y]]
	lines.append("%d frames a second" % now.frames)
	if _slowest < INF:
		lines.append("slowest %d" % _slowest)
	_speed.text = "\n".join(lines)
	if _picture and _seconds == PICTURE_AFTER:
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
	_view.add_child(over)
	var keys := Label.new()
	keys.text = "1 Day   2 Dusk   3 Night   F11 Full screen   Esc Close"
	var sharp := maxf(1.0, DisplayServer.screen_get_dpi() / 96.0)
	for label: Label in [_speed, keys]:
		label.add_theme_font_size_override("font_size", roundi(18 * sharp))
		label.add_theme_color_override("font_outline_color", Color.BLACK)
		label.add_theme_constant_override("outline_size", roundi(6 * sharp))
		over.add_child(label)
	_speed.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT, Control.PRESET_MODE_MINSIZE, 16)
	keys.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_LEFT, Control.PRESET_MODE_MINSIZE, 16)


func _on_key(event: InputEvent) -> void:
	if not event is InputEventKey or not event.pressed or event.echo:
		return
	var window := _view.get_window()
	if LIGHTS.has(event.keycode):
		_fight.scene.light = LIGHTS[event.keycode]
		_view._light(_fight.scene.light)
	elif event.keycode == KEY_F11:
		var is_full := window.mode == Window.MODE_FULLSCREEN
		window.mode = Window.MODE_WINDOWED if is_full else Window.MODE_FULLSCREEN
	elif event.keycode == KEY_ESCAPE:
		_view.get_tree().quit()


func _save_picture() -> void:
	await RenderingServer.frame_post_draw
	var saved := _view.get_viewport().get_texture().get_image().save_png(_picture)
	print("PICTURE %s, drawn with %s on %s" % [
		error_string(saved),
		RenderingServer.get_current_rendering_method(),
		RenderingServer.get_video_adapter_name(),
	])
	_view.get_tree().quit(saved)
