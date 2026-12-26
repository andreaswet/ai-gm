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
	await _a_turn()
	current_scene.go("/campaigns/the-long-road/story")  # a page without a screen here
	await _seen("Open in the browser")
	_press("Campaigns")
	await _seen("Sign out")
	current_scene.go("/campaigns/none-of-ours")
	await _seen("The server could not do that. Try again.")
	_press("Sign out")
	await _seen("Open campaigns")
	quit(0)


## Sends a turn with Enter, sends one that the server refuses, and takes the first one back.
func _a_turn() -> void:
	await _until(func() -> bool: return root.gui_get_focus_owner() is TextEdit, "the field in focus")
	await _write("I look for a boat.")
	await _seen("I look for a boat.")
	await _until(func() -> bool: return _with("You act: I look for a boat.") != [], "the turn told")
	var long := "?" + "why ".repeat(501)
	await _write(long)
	await _until(func() -> bool: return _typed().text == long and _typed().editable, "the refused words back")
	if root.gui_get_focus_owner() != _typed():
		_fail("the field lost the focus")
	_typed().text = ""
	_press("Menu")
	_press("Undo last turn")
	_press("Yes, undo turn 1")
	await _until(func() -> bool: return _with("I look for a boat.").is_empty(), "the turn taken back")


func _write(words: String) -> void:
	_typed().text = words
	for down: bool in [true, false]:
		var enter := InputEventKey.new()
		enter.keycode = KEY_ENTER
		enter.pressed = down
		root.push_input(enter)
	await process_frame


func _typed() -> TextEdit:
	return root.gui_get_focus_owner() as TextEdit


## Every control on the screen that shows these words, or is called so.
func _with(words: String) -> Array[Node]:
	return root.find_children("*", "Control", true, false).filter(func(each: Node) -> bool:
		if not each.is_visible_in_tree() or each is TextEdit:
			return false
		var shown: String = each.get_parsed_text() if each is RichTextLabel else str(each.get("text"))
		return shown == words or (each is BaseButton and each.accessibility_name == words)
	)


func _seen(words: String) -> void:
	await _until(func() -> bool: return _with(words) != [], words)


func _until(there: Callable, what: String) -> void:
	var until := Time.get_ticks_msec() + PATIENCE * 1000
	while not there.call():
		if Time.get_ticks_msec() > until:
			_fail("never saw: " + what)
			return
		await process_frame


func _fail(why: String) -> void:
	printerr("ERROR: ", why)
	quit(1)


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
	_fail("no button: " + words)
