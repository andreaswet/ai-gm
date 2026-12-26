extends "res://program/column.gd"
## Where the server is, and its password. The address is kept on this computer; the password isn't.

var _address: LineEdit
var _password: LineEdit


func _fill() -> void:
	title("AI Game Master")
	_address = _field("Server address", program.server.address, "https://")
	_password = _field("Campaign password", "", "")
	_password.secret = true
	_password.text_submitted.connect(func(_text: String) -> void: _open())
	_address.text_submitted.connect(func(_text: String) -> void: _password.grab_focus())
	button("Open campaigns", _open, "MainButton")
	button("Speed test", program.test_speed)
	say(told.get("notice", ""), Look.MUTED)
	(_password if _address.text else _address).grab_focus()


func _field(called: String, text: String, hint: String) -> LineEdit:
	var pair := VBoxContainer.new()
	pair.add_theme_constant_override("separation", 4)
	pair.add_child(Look.words(called, 17, Look.MUTED))
	var field := LineEdit.new()
	field.text = text
	field.placeholder_text = hint
	field.accessibility_name = called
	field.custom_minimum_size.y = 54
	pair.add_child(field)
	column.add_child(pair)
	return field


## What was typed stays, and what is wrong is ready to be typed over.
func _refuse(wrong: String, field: LineEdit) -> void:
	say(wrong)
	field.grab_focus()
	field.select_all()


func _open() -> void:
	var server: Node = program.server
	var wrong: String = server.choose(_address.text)
	if wrong:
		_refuse(wrong, _address)
		return
	wait()
	var answer: Dictionary = await server.ask("/login")  # its form has a key of its own
	if answer.page == "login":
		answer = await server.ask("/login", {"password": _password.text})
	match answer.page:
		"login":
			_refuse(answer.error, _password)
		"campaigns":
			server.remember()
			program.show_page(answer)
		_:  # nothing there, or something that isn't the game
			_refuse("No server answers at this address.", _address)
