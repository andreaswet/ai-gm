extends Node
## The game as a program of its own (D-394). It shows the screen the server names and sends back
## what was pressed. It decides nothing: rules, saves and the game master stay on the server.
##
## `-- picture=FILE` plays the speed test, saves what is seen and stops: build checks use it.

const Look := preload("res://program/look.gd")
const Server := preload("res://program/server.gd")
const SpeedTest := preload("res://program/speed_test.gd")
const Campaigns := preload("res://program/campaigns.gd")
const Elsewhere := preload("res://program/elsewhere.gd")
const Play := preload("res://program/play.gd")
const SignIn := preload("res://program/sign_in.gd")

const DRAWN_AT := 900.0  ## The window's height at which the screens keep the sizes they are given.
const SMALLEST := Vector2i(1280, 720)

var server := Server.new()
var _theme := Look.theme()
var _screen: Node
var _asking := false


func _ready() -> void:
	var window := get_window()
	window.min_size = SMALLEST
	window.size_changed.connect(_fit)
	_fit()
	add_child(server)
	for given in OS.get_cmdline_user_args():
		if given.begins_with("picture="):
			test_speed(given.trim_prefix("picture="))
			return
	show_page({"page": "login"})


## Asks the server for a page, or posts a form to it, and shows what it answers. Without an answer
## to show, the screen stays as it is and says so.
func go(path: String, fields := {}, patience := Server.PATIENCE) -> void:
	if _asking:
		return
	_asking = true
	_screen.wait()
	var told := await server.ask(path, fields, patience)
	_asking = false
	if told.page == "lost":
		_screen.say("No answer from the server. Try again.")
	elif told.page == "failed":
		_screen.say("The server could not do that. Try again.")
	else:
		if told.page == "login" and path != "/logout":
			told.notice = "Signed out. Enter the password again."
		show_page(told)


func show_page(told: Dictionary) -> void:
	var screen: Control
	match told.page:
		"login":
			screen = SignIn.new()
		"campaigns":
			screen = Campaigns.new()
		"play":
			screen = Play.new()
		_:
			screen = Elsewhere.new()
	screen.program = self
	screen.told = told
	screen.theme = _theme
	screen.set_anchors_preset(Control.PRESET_FULL_RECT)
	_show(screen)


func test_speed(picture := "") -> void:
	var test := SpeedTest.new()
	test.picture = picture
	test.closed.connect(show_page.bind({"page": "login"}))
	_show(test)


## Opens today's page of the game in the browser, for what has no screen here yet.
func open_in_browser(path: String) -> void:
	OS.shell_open(server.address + path)


func _show(screen: Node) -> void:
	if _screen:
		_screen.queue_free()
	_screen = screen
	add_child(screen)


## The game may have gone on in the browser while the window was not in use.
func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_IN and _screen and _screen.has_method("look_again"):
		_screen.look_again()


func _unhandled_key_input(event: InputEvent) -> void:
	if event.is_pressed() and not event.is_echo() and event.keycode == KEY_F11:
		full_screen()


func full_screen() -> void:
	var window := get_window()
	var is_full := window.mode == Window.MODE_FULLSCREEN
	window.mode = Window.MODE_MAXIMIZED if is_full else Window.MODE_FULLSCREEN


## Words and plates grow with the window; the 3D world is always drawn at its real size.
func _fit() -> void:
	var window := get_window()
	window.content_scale_factor = maxf(1.0, window.size.y / DRAWN_AT)
