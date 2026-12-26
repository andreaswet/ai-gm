extends Node3D
## The 3D fight view (D-236, D-259). It draws the fight data it is given (D-254), acts out what
## happened, and tells the page what the mouse points at and what was clicked. It decides
## nothing and holds no words: those are the page's around it in a browser, fight.html and
## fight3d.js, and in the program its own screens', in program/ (D-394).

const Builder := preload("res://builder.gd")
const Ground := preload("res://ground.gd")
const Figure := preload("res://figure.gd")
const Marks := preload("res://marks.gd")
const Place := preload("res://place.gd")
const PlanningCamera := preload("res://camera.gd")
const Light := preload("res://light/light.gd")
const Before := preload("res://light/before.gd")

const STEP := 0.17  ## Seconds a square takes to walk, at most.
const WALK := 1.0  ## Seconds the longest walk takes.
const SETTLED := 0.7  ## Seconds from the last hit until all is settled (issue #918).
const SHOT_LANDS := 0.9  ## In a close shot the hit comes later,
const SHOT_HOLDS := 1.1  ## and is looked at this long.
const LONGEST := 9.0  ## Seconds a whole round takes, about, however many fight.

## The page's half of the talk: JavaScript's window.fightHost. The program sets a node of its own,
## with the same calls but ready(), before it adds the view.
var host
var fight := {}
var figures := {}
var ground := Ground.new()
var marks := Marks.new()
var place := Place.new()
var camera := PlanningCamera.new()
var light: Node3D

var _calls := []  # kept here, or JavaScript's hold on them would be lost
var _drawn := ""  # the map as it is drawn, as text
var _lit := ""  # the light that is in place
var _marked := {"targets": [], "square": ""}
var _pointed := {}
var _mouse := Vector2.ZERO
var _over := false  # whether the mouse is over the view, not a panel of the page
var _moved := true  # the mouse, since it was last looked at
var _held := false
var _slid := 0.0  # how far the mouse has gone with the button down
var _fingers := {}  # where each finger on the window is
var _touch := false  # whether a finger or a mouse was used last

var _acting := false
var _skip := false  # to the end
var _hurry := false  # past this close shot
var _pace := 1.0
var _new := true  # nothing has been shown yet
var _watch: Array[Vector3] = []  # what is to be in sight once the page's panels are known
var _end: Array[Vector3] = []  # where the fight ended
var _done := {}  # the events acted out ahead of their place
var _landed := 0  # when the last blow did, in milliseconds
var _rated := 0  # when the last speed reading was given, in milliseconds


func _ready() -> void:
	add_child(place)
	add_child(ground)
	add_child(marks)
	add_child(camera)
	if OS.has_feature("web"):
		host = JavaScriptBridge.get_interface("fightHost")
		var view = JavaScriptBridge.create_object("Object")
		for call_name: String in ["settle", "play", "skip", "hurry", "mark", "fit", "over"]:
			var back := JavaScriptBridge.create_callback(Callable(self, "_on_" + call_name))
			_calls.append(back)
			view[call_name] = back
		var window := JavaScriptBridge.get_interface("window")
		window.fightView = view
		if window.matchMedia("(prefers-reduced-motion: reduce)").matches:
			RenderingServer.global_shader_parameter_set("light_moves", 0.0)
		host.ready()


## Puts the light of the story's hour in place. "before" is the look the view had until its
## overhaul began, kept to compare with.
func _light(called: String) -> void:
	if called == _lit:
		return
	_lit = called
	if light:
		light.queue_free()
	Builder.before = called == "before"
	light = Before.new() if Builder.before else Light.new()
	add_child(light)
	light.show_mood(called)


# -- what the page asks for -------------------------------------------------------------------


## Shows the fight as it stands. Without a map the fight is over: all stays as its end left it.
func _on_settle(args: Array) -> void:
	_settle(JSON.parse_string(args[0]))


func _on_play(args: Array) -> void:
	_act_out(JSON.parse_string(args[0]))


func _on_skip(_args: Array) -> void:
	_skip = true


func _on_hurry(_args: Array) -> void:
	_hurry = true


## What is picked in the action bar: the figures it can be aimed at, or a square to walk to.
func _on_mark(args: Array) -> void:
	_marked = JSON.parse_string(args[0])
	_draw_marks()


## Whether the mouse is over the view. Godot tells of a mouse over a panel too.
func _on_over(args: Array) -> void:
	_over = args[0]
	_moved = true


## The part of the window no panel covers, as fractions: left, top, right, bottom.
func _on_fit(args: Array) -> void:
	var left := float(args[0])
	var above := float(args[1])
	camera.clear_part = Rect2(left, above, maxf(0.2, float(args[2]) - left), maxf(0.2, float(args[3]) - above))
	if _new:
		camera.frame(_watch)
	elif _watch:
		camera.ensure(_watch)
	_new = false
	_watch = []
	_moved = true


func _settle(now: Dictionary) -> void:
	_watch = []
	if _touch:
		_point({})
	if now.map == null:
		_finish(now.events)
		fight.actor = null
		fight.reach = []
		fight.targets = {}
		_draw_marks()
		return
	fight = now
	_light(str((now.get("scene", {}) as Dictionary).get("light", "day")))
	_build(now)
	var here := {}
	for seen: Dictionary in now.figures:
		here[seen.id] = true
		var who := _figure(seen)
		who.square = seen.at
		who.position = ground.place(Ground.parse(seen.at))
		who.lie(seen.lying if seen.lying else "")
		who.turn(seen.facing)
	for id: String in figures.keys():
		if not here.has(id):
			_remove(id)
	ground.show_floor(_floor_shown())
	if _new:
		for who: Figure in figures.values():
			who.still()
			_watch.append(who.position)
		camera.limits = Rect2(0, 0, ground.columns * Ground.SIDE, ground.rows * Ground.SIDE)
	elif figures.has(str(now.actor)):
		_watch.append(figures[str(now.actor)].position)
	_moved = true
	_draw_marks()


## Puts everyone where these events leave them, for a fight whose end wasn't watched: it is
## over, so there are no figures in its data. What was acted out already changes nothing.
func _finish(events: Array) -> void:
	for event: Dictionary in events:
		var who: Figure = figures.get(event.get("who", ""))
		if not who:
			continue
		match event["do"]:
			"move", "climb":
				who.square = event.path[-1]
				who.position = ground.place(Ground.parse(who.square))
			"fall":
				who.lie(event.how)
			"rise":
				who.lie("")
			"leave":
				_remove(event.who)
	if events:
		_end = []
	for event: Dictionary in events:
		var who: Figure = figures.get(event.get("who", ""))
		if who:
			_end.append(who.position)
	_watch = _end.duplicate()


func _build(now: Dictionary) -> void:
	var text := JSON.stringify(now.map)
	if text != _drawn:
		_drawn = text
		ground.build(now.map, str(now.get("setting", "")), place.show_board(now.map.id, Ground.corners(now.map)))


## The figure for a row of the fight data, made when it is new.
func _figure(seen: Dictionary) -> Figure:
	if not figures.has(seen.id):
		var who := Figure.new()
		add_child(who)
		who.setup(seen, figures.size())
		who.position = ground.place(Ground.parse(seen.at))
		who.square = seen.at
		who.turn(seen.facing)
		who.still()
		figures[seen.id] = who
	return figures[seen.id]


func _remove(id: String) -> void:
	figures[id].queue_free()
	figures.erase(id)


## The highest floor drawn solid: that of whoever acts.
func _floor_shown() -> int:
	var who: Figure = figures.get(str(fight.actor))
	return Ground.parse(who.square).z if who else 0


# -- acting it out ----------------------------------------------------------------------------


func _act_out(next: Dictionary) -> void:
	_acting = true
	_skip = false
	_done.clear()
	_landed = 0
	_draw_marks()
	var events: Array = next.events
	_pace = clampf(LONGEST / maxf(0.1, _length(events)), 0.4, 1.0)
	for at in events.size():
		if _skip:
			break
		if not _done.has(at):
			host.act(at)
			await _act(events, at, next)
	while _landed and not _skip and Time.get_ticks_msec() < _landed + SETTLED * 1000.0:
		await get_tree().process_frame
	camera.open()
	host.shot(-1)
	_acting = false
	host.done()


## About how long these take at the usual pace, close shots left out.
func _length(events: Array) -> float:
	var out := 0.0
	for event: Dictionary in events:
		match event["do"]:
			"move", "climb":
				out += minf(WALK, STEP * (event.path.size() - 1))
			"attack":
				out += Figure.BLOW + 0.3
			_:
				out += 0.2
	return out


func _act(events: Array, at: int, next: Dictionary) -> void:
	var event: Dictionary = events[at]
	var who: Figure = figures.get(event.get("who", ""))
	match event["do"]:
		"move", "climb":
			if who:
				await _walk(who, event.path)
		"attack":
			var target: Figure = figures.get(event.target)
			if who and target:
				await _strike(events, at, who, target)
		"hurt":
			if who:
				who.play("flinch")
				_land(at, who)
				await _wait(0.35 * _pace)
		"fall":
			if who:
				who.lie(event.how)
				await _wait(0.2 * _pace)
		"rise":
			if who:
				who.lie("")
				await _wait(0.3 * _pace)
		"join":
			for seen: Dictionary in next.figures:
				if seen.id == event.who:
					who = _figure(seen)
					who.square = event.at
					who.position = ground.place(Ground.parse(event.at))
					camera.ensure([who.position])
					await _grow(who, 0.0, 1.0)
		"leave":
			if who:
				await _grow(who, 1.0, 0.0)
				_remove(event.who)
				_draw_marks()
		_:  # the board itself changed: a door opened, a crate broke
			if next.map != null:
				_build(next)
			await _wait(0.2 * _pace)


func _walk(who: Figure, squares: Array) -> void:
	var spots: Array[Vector3] = []
	for square: String in squares:
		spots.append(ground.place(Ground.parse(square)))
	camera.ensure([spots[0], spots[-1]])
	who.play("walk")
	var whole := minf(STEP * (spots.size() - 1), WALK) * _pace
	var start := Time.get_ticks_msec()
	var trod := 0  # squares that the footprints have reached
	while not _skip:
		var gone := (Time.get_ticks_msec() - start) / 1000.0 / whole * (spots.size() - 1)
		if gone >= spots.size() - 1:
			break
		var from := spots[int(gone)]
		var to := spots[int(gone) + 1]
		var spot := from.lerp(to, fmod(gone, 1.0))
		if not (squares[int(gone)] + squares[int(gone) + 1]).contains("/"):
			spot.y = ground.height_at(spot.x, spot.z)
		who.position = spot
		while trod <= int(gone):
			ground.tread(who.id, spots[trod])
			trod += 1
		ground.tread(who.id, spot)
		who.face(to)
		await get_tree().process_frame
	for spot in spots.slice(trod):
		ground.tread(who.id, spot)
	who.position = spots[-1]
	who.square = squares[-1]
	who.play("idle")


func _strike(events: Array, at: int, who: Figure, target: Figure) -> void:
	var event: Dictionary = events[at]
	var is_shot: bool = event.get("shot", false)
	var pace := _pace
	var lands := Figure.BLOW * pace
	who.face(target.position)
	if not target.lying:
		target.face(who.position)
	if is_shot:
		_hurry = false
		host.shot(at)
		camera.close(who.position, target.position)
		_clear_sight(who, target)
		lands = SHOT_LANDS
		pace = SHOT_LANDS / Figure.BLOW
	else:
		camera.ensure([who.position, target.position])
	var from_afar := who.position.distance_to(target.position) > Ground.SIDE * 2.9
	who.play("shoot" if from_afar else "strike", pace)
	if from_afar:
		_fly(who, target, lands)
	await _wait(lands)
	if _skip:
		_everyone_seen()
		return
	target.play("flinch" if event.hit else "dodge")
	_land(at, target)
	# What the blow did shows with it: the one it fells falls at once.
	for later in range(at + 1, events.size()):
		var after: Dictionary = events[later]
		if after["do"] != "fall" or after.who != event.target:
			break
		target.lie(after.how)
		_done[later] = true
	await _wait(SHOT_HOLDS if is_shot else 0.3 * _pace)
	if is_shot:
		camera.open()
		_everyone_seen()
		host.shot(-1)
		await _wait(0.25)
	_hurry = false


## Takes away whoever stands between the close shot's camera and the two it shows.
func _clear_sight(who: Figure, target: Figure) -> void:
	var eye := camera.close_spot()
	var middle := (who.position + target.position) / 2.0
	for other: Figure in figures.values():
		if other == who or other == target:
			continue
		for shown: Vector3 in [who.position, target.position, middle]:
			var near := Geometry2D.get_closest_point_to_segment(_flat(other.position), _flat(eye), _flat(shown))
			if near.distance_to(_flat(other.position)) < 0.9 and near.distance_to(_flat(shown)) > 0.5:
				other.visible = false


func _everyone_seen() -> void:
	for who: Figure in figures.values():
		who.visible = true


func _flat(spot: Vector3) -> Vector2:
	return Vector2(spot.x, spot.z)


## Something small flies from one to the other and is there when the blow lands.
func _fly(who: Figure, target: Figure, seconds: float) -> void:
	var shape := BoxMesh.new()
	shape.size = Vector3(0.05, 0.05, 0.6)
	var arrow := MeshInstance3D.new()
	arrow.mesh = shape
	arrow.material_override = Builder.paint()
	add_child(arrow)
	var from := who.above(1.4)
	var to := target.above(0.3 if target.lying else 1.2)
	arrow.look_at_from_position(from, to, Vector3.UP if absf((to - from).normalized().y) < 0.99 else Vector3.BACK)
	var away := create_tween()
	away.tween_interval(seconds * 0.6)
	away.tween_property(arrow, "position", to, seconds * 0.4)
	away.tween_callback(arrow.queue_free)


func _grow(who: Figure, from: float, to: float) -> void:
	var grow := create_tween()
	who.scale = Vector3.ONE * maxf(0.01, from)
	grow.tween_property(who, "scale", Vector3.ONE * maxf(0.01, to), 0.25 * _pace)
	await _wait(0.3 * _pace)
	grow.kill()
	who.scale = Vector3.ONE


## Tells the page that a blow landed, and where on the window.
func _land(at: int, on: Figure) -> void:
	_landed = Time.get_ticks_msec()
	var spot := camera.unproject_position(on.head()) / get_viewport().get_visible_rect().size
	host.landed(JSON.stringify({"at": at, "x": clampf(spot.x, 0, 1), "y": clampf(spot.y, 0, 1)}))


## Waits by the clock on the wall: Godot's own runs slow when a frame takes long.
func _wait(seconds: float) -> void:
	var until := Time.get_ticks_msec() + seconds * 1000.0
	while Time.get_ticks_msec() < until and not _skip and not _hurry:
		await get_tree().process_frame


# -- the mouse --------------------------------------------------------------------------------


func _input(event: InputEvent) -> void:
	if event is InputEventScreenTouch:
		_on_finger(event)
	elif event is InputEventScreenDrag:
		if _fingers.size() == 1:
			_drag(event.relative)
		elif _fingers.size() == 2 and _fingers.has(event.index):
			for index: int in _fingers:
				if index != event.index:
					camera.pinch(_fingers[event.index] - _fingers[index], event.position - _fingers[index])
		_fingers[event.index] = event.position
	elif _fingers:
		pass  # a browser tells of a finger as a mouse that moves too
	elif event is InputEventMouseMotion:
		_touch = false
		_mouse = event.position
		_moved = true
		if event.button_mask & MOUSE_BUTTON_MASK_RIGHT and _over:
			camera.turn(event.relative.x)
		elif _held:
			_drag(event.relative)
	elif event is InputEventMouseButton and (_over or not event.pressed):
		match event.button_index:
			MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN:
				if event.pressed:
					var way := -1.0 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0
					camera.zoom(way * (event.factor if event.factor else 1.0))
			MOUSE_BUTTON_LEFT:
				if event.pressed:
					_mouse = event.position
					_slid = 0.0
				elif _held and _is_tap() and not _acting:
					var on := _under_mouse()
					if on:
						host.press(JSON.stringify(on))
				_held = event.pressed


## A finger can't point without a touch, so the first tap on something points at it and the
## second one acts.
func _on_finger(event: InputEventScreenTouch) -> void:
	if not _touch:
		_touch = true
		_point({})
	if event.pressed:
		_slid = INF if _fingers else 0.0  # two fingers never tap
		_fingers[event.index] = event.position
		return
	_fingers.erase(event.index)
	if _fingers or not _is_tap() or _acting:
		return
	_mouse = event.position
	var on := _under_mouse()
	if on != _pointed:
		_point(on)
	elif on:
		host.press(JSON.stringify(on))


func _drag(by: Vector2) -> void:
	_slid += by.length()
	if not _is_tap():
		camera.slide(by)


## Whether the button or finger that is down has stayed where it was put, near enough.
func _is_tap() -> bool:
	return _slid <= (10.0 if _touch else 6.0) * DisplayServer.screen_get_scale()


func _process(delta: float) -> void:
	_rate()
	var people: Array[Vector3] = []
	for who: Figure in figures.values():
		who.wading = ground.depth_at(who.position)
		people.append(who.position)
	if light:
		light.follow(camera)
		if people and not Builder.before:
			light.gather(people, delta)
	if fight.is_empty() or not (_moved or camera.moving()):
		return
	_moved = false
	var on := {} if _acting else _pointed if _touch else _under_mouse() if _over else {}
	if on != _pointed:
		_point(on)


func _point(on: Dictionary) -> void:
	_pointed = on
	host.point(JSON.stringify(on) if on else "")
	_draw_marks()
	if _touch:
		return  # setting the cursor would come back as a mouse that moved
	var live: bool = on.has("who") and fight.targets.has(on.who) or on.has("square") and not _way(on.square).is_empty()
	Input.set_default_cursor_shape(Input.CURSOR_POINTING_HAND if live else Input.CURSOR_ARROW)


## Who or which square is under the mouse: {"who": id}, {"square": "D8"} or nothing.
func _under_mouse() -> Dictionary:
	var from := camera.project_ray_origin(_mouse)
	var along := camera.project_ray_normal(_mouse)
	var best := INF
	var out := {}
	for who: Figure in figures.values():
		var low := who.above(0.2)
		var high := who.head()
		var near := Geometry3D.get_closest_points_between_segments(from, from + along * 200.0, low, high)
		var reach := 0.7 if who.lying in ["down", "dead"] else 0.42
		var distance := from.distance_to(near[0])
		# Whoever lies on the ground never hides one who stands.
		if near[0].distance_to(near[1]) < reach and distance + (100.0 if who.lying else 0.0) < best:
			best = distance + (100.0 if who.lying else 0.0)
			out = {"who": who.id}
	if out or along.y >= 0.0:
		return out
	var ways := {}
	for way: Dictionary in fight.reach:
		ways[way.at] = true
	var square := ground.pick(from, along, _floor_shown(), ways)
	return {} if square == Ground.NONE else {"square": Ground.name_of(square)}


func _way(square: String) -> Array:
	for way: Dictionary in fight.reach:
		if way.at == square:
			return way.path
	return []


# -- what lies over the ground ----------------------------------------------------------------


func _draw_marks() -> void:
	if fight.is_empty():
		return
	var lit: Array = [] if _acting else _marked.targets.duplicate()
	if not _acting and fight.targets.has(_pointed.get("who", "")):
		lit.append(_pointed.who)
	marks.rings(figures, "" if _acting else str(fight.actor), lit)
	if _acting:
		return
	var picked: String = _marked.square
	if picked:
		marks.reach(ground, fight.reach)
	var path := _way(_pointed.get("square", picked))
	if path.is_empty() and picked:
		path = _way(picked)
	if path:
		marks.path(ground, path)


## The reading for the speed test (D-236's gate), once a second by the real clock: Godot's own
## seconds stretch when the frames are slow, just when the reading matters most.
func _rate() -> void:
	if host == null or Time.get_ticks_msec() - _rated < 1000:
		return
	_rated = Time.get_ticks_msec()
	var frame := {
		"frames": int(Engine.get_frames_per_second()),
		"draws": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		"triangles": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
	}
	host.rate(JSON.stringify(frame))
