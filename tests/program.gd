extends SceneTree
## Plays the desktop program as a person would, for test_program.py. Ends with 0 when all is well.
## usage: godot --headless --path <project> -s program.gd -- <address> <password>

const PATIENCE := 20.0  ## Seconds to wait for one thing.


func _initialize() -> void:
	change_scene_to_file("res://program/program.tscn")
	_play.call_deferred(OS.get_cmdline_user_args())


func _play(given: PackedStringArray) -> void:
	await _seen("Open campaigns")
	_field("Server address").text = "http://somewhere.example"
	_press("Open campaigns")
	await _seen("The address must begin with https://.")
	_field("Server address").text = given[0]
	_field("Campaign password").text = "wrong"
	_press("Open campaigns")
	await _seen("Incorrect password.")
	_field("Campaign password").text = given[1]
	_press("Open campaigns")
	await _seen("Sign out")
	_press("the long road")
	await _seen("Open in the browser")
	_press("Campaigns")
	await _seen("Sign out")
	current_scene.go("/campaigns/none-of-ours")
	await _seen("The server could not do that. Try again.")
	_press("Sign out")
	await _seen("Open campaigns")
	quit(0)


## Every control on the screen that shows these words.
func _with(words: String) -> Array[Node]:
	return root.find_children("*", "Control", true, false).filter(
		func(each: Node) -> bool: return each.is_visible_in_tree() and str(each.get("text")) == words
	)


func _seen(words: String) -> void:
	var until := Time.get_ticks_msec() + PATIENCE * 1000
	while not _with(words):
		if Time.get_ticks_msec() > until:
			printerr("ERROR: never saw: ", words)
			quit(1)
			return
		await process_frame


func _field(called: String) -> LineEdit:
	for each: LineEdit in root.find_children("*", "LineEdit", true, false):
		if each.accessibility_name == called and not each.is_queued_for_deletion():
			return each
	return null


## Presses the button with these words, or the one they stand on.
func _press(words: String) -> void:
	for each: Node in _with(words):
		while each and not each is BaseButton:
			each = each.get_parent()
		if each:
			each.pressed.emit()
			return
	printerr("ERROR: no button: ", words)
	quit(1)
