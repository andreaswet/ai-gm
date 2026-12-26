extends "res://program/column.gd"
## A part of the game that has no screen here yet: today's page has it, in the browser.


func _fill() -> void:
	title("This part is played in the browser for now.", 24)
	var open := button("Open in the browser", program.open_in_browser.bind(told.path), "MainButton")
	button("Campaigns", program.go.bind("/"))
	open.grab_focus()


func _unhandled_key_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_cancel"):
		program.go("/")
