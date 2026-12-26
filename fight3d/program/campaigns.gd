extends "res://program/column.gd"
## The saved campaigns, the last played first. Each row opens one.

const ROW := 48
const GAP := 8
const SHOWN := 8  ## Rows before the list scrolls.
const AROUND := 250  ## What stands above and below the list, in pixels.


func _init() -> void:
	wide = 640


func _fill() -> void:
	title("Campaigns")
	if not told.campaigns:
		column.add_child(Look.words("No saved campaigns yet.", 17, Look.MUTED))
	var list := VBoxContainer.new()
	list.size_flags_horizontal = SIZE_EXPAND_FILL
	list.add_theme_constant_override("separation", GAP)
	var scrolls: bool = told.campaigns.size() > SHOWN
	for campaign: Dictionary in told.campaigns:
		list.add_child(_row(campaign, wide - 64 - (14 if scrolls else 0)))
	var frame := ScrollContainer.new()
	frame.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	frame.follow_focus = true
	frame.scroll_hint_mode = ScrollContainer.SCROLL_HINT_MODE_ALL
	var beside := MarginContainer.new()  # so that the scroll bar covers no row
	beside.size_flags_horizontal = SIZE_EXPAND_FILL
	beside.add_theme_constant_override("margin_right", 6 if scrolls else 0)
	beside.add_child(list)
	frame.add_child(beside)
	column.add_child(frame)
	var foot := HBoxContainer.new()
	foot.add_theme_constant_override("separation", 12)
	column.add_child(foot)
	button("New campaign · in the browser", program.open_in_browser.bind("/")).reparent(foot)
	button("Sign out", program.go.bind("/logout", {"out": "1"})).reparent(foot)
	for each: Button in foot.get_children():
		each.size_flags_horizontal = SIZE_EXPAND_FILL
	var fit := func() -> void:
		var shown := 0.0
		for row: Control in list.get_children().slice(0, SHOWN):
			shown += row.size.y + GAP
		frame.custom_minimum_size.y = minf(shown, size.y - AROUND)
	await get_tree().process_frame  # the rows know their heights then
	fit.call()
	resized.connect(fit)
	if told.campaigns:
		list.get_child(0).grab_focus()
		frame.set_deferred("scroll_vertical", 0)


## The name and when it was played on one line, or on two when they don't fit beside each other.
func _row(campaign: Dictionary, room: int) -> Button:
	var row := Button.new()
	row.theme_type_variation = "RowButton"
	row.accessibility_name = "%s. %s" % [campaign.title, campaign.note]
	row.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	row.pressed.connect(program.go.bind("/campaigns/" + campaign.name))
	var called := Look.words(campaign.title, 24, Look.BRASS, Look.display)
	var note := Look.words(campaign.note, 15, Look.MUTED, Look.italic)
	var needs := Look.display.get_string_size(campaign.title, HORIZONTAL_ALIGNMENT_LEFT, -1, 24).x
	needs += Look.italic.get_string_size(campaign.note, HORIZONTAL_ALIGNMENT_LEFT, -1, 15).x
	var together := needs + 32 + 24 < room
	var words := BoxContainer.new()
	words.vertical = not together
	words.alignment = BoxContainer.ALIGNMENT_CENTER
	words.mouse_filter = MOUSE_FILTER_IGNORE
	words.add_theme_constant_override("separation", 24 if together else 0)
	words.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	words.offset_left = 16
	words.offset_right = -16
	if together:
		called.size_flags_horizontal = SIZE_EXPAND_FILL
		note.autowrap_mode = TextServer.AUTOWRAP_OFF
	words.add_child(called)
	words.add_child(note)
	row.add_child(words)
	# A button doesn't grow with what stands on it.
	row.custom_minimum_size.y = ROW
	words.minimum_size_changed.connect(
		func() -> void: row.custom_minimum_size.y = maxf(ROW, words.get_combined_minimum_size().y + 12)
	)
	return row
