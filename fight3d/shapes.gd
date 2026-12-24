extends RefCounted
## The look of each name on the map: a finished model where there is one, else a plain shape.
##
## A model is looked for under the setting's own name for the thing, then the setting's general
## one for its kind, then the shared ones, and last comes the plain shape of its kind (D-236).
## Models lie in models/<setting>/<name>.glb and models/shared/<name>.glb. They are made for
## squares of 1.5 m and never committed.

const Builder := preload("res://builder.gd")

const SIDE := 1.5
const WALL := 1.15  ## Walls are cut off at chest height, so nobody stands hidden behind one.
const STONE := Color("8d8578")
const WOOD := Color("8a5f3a")
const DARK_WOOD := Color("5d3f27")
const LEAF := Color("5c7a3d")

static var _made := {}


static func of(name: String, kind: String, setting: String, edge := false) -> Mesh:
	var key := "%s/%s/%s/%s" % [setting, name, kind, edge]
	if not _made.has(key):
		var model := _model([setting + "/" + name, setting + "/" + kind, "shared/" + name, "shared/" + kind])
		_made[key] = model if model != null else _plain_edge(name, kind) if edge else _plain(name, kind)
	return _made[key]


static func _model(places: Array[String]) -> Mesh:
	for place in places:
		var path := "res://models/%s.glb" % place
		if ResourceLoader.exists(path):
			var scene: Node = (load(path) as PackedScene).instantiate()
			var parts := scene.find_children("*", "MeshInstance3D", true, false)
			var found: Mesh = (parts[0] as MeshInstance3D).mesh if parts else null
			scene.free()
			if found != null:
				return Builder.painted(found)
	return null


## Something that stands on a square.
static func _plain(name: String, kind: String) -> Mesh:
	var out := Builder.new()
	if name.contains("barrel"):
		out.post(Vector3.ZERO, Vector3(0, 0.4, 0), 0.36, 0.44, WOOD)
		out.post(Vector3(0, 0.4, 0), Vector3(0, 0.8, 0), 0.44, 0.36, WOOD)
		out.post(Vector3(0, 0.78, 0), Vector3(0, 0.82, 0), 0.33, 0.33, DARK_WOOD)
	elif name.contains("rock") or name.contains("boulder"):
		out.ball(Vector3(0.05, 0.3, 0), Vector3(0.68, 0.75, 0.6), STONE)
		out.ball(Vector3(-0.35, 0.15, 0.3), Vector3(0.35, 0.4, 0.3), STONE.darkened(0.1))
	elif name.contains("mast") or name.contains("pillar") or name.contains("post"):
		out.post(Vector3.ZERO, Vector3(0, 2.6, 0), 0.22, 0.18, WOOD if name.contains("mast") else STONE)
	elif kind == "tree":
		out.post(Vector3.ZERO, Vector3(0, 1.3, 0), 0.16, 0.1, DARK_WOOD)
		out.ball(Vector3(0, 1.75, 0), Vector3(0.62, 0.6, 0.62), LEAF)
		out.ball(Vector3(0.2, 2.2, -0.1), Vector3(0.4, 0.42, 0.4), LEAF.lightened(0.08))
	elif kind == "bush":
		out.ball(Vector3(-0.25, 0.3, 0.1), Vector3(0.42, 0.42, 0.42), LEAF)
		out.ball(Vector3(0.28, 0.25, -0.15), Vector3(0.38, 0.36, 0.4), LEAF.darkened(0.12))
	elif kind == "wall":
		out.box(Vector3(SIDE, WALL + 0.5, SIDE), Vector3(0, WALL / 2.0 - 0.25, 0), STONE)
	elif kind == "half_wall":
		out.box(Vector3(1.05, 0.7, 1.05), Vector3(0, 0.35, 0), WOOD)
		out.box(Vector3(1.13, 0.08, 1.13), Vector3(0, 0.7, 0), DARK_WOOD)
	else:
		out.box(Vector3(0.6, 0.45, 0.6), Vector3(0, 0.22, 0), WOOD)
	return out.mesh()


## Something on the line between two squares, along x.
static func _plain_edge(name: String, kind: String) -> Mesh:
	var out := Builder.new()
	var ship := name.contains("hull") or name.contains("bulkhead") or name.contains("cabin")
	var stuff := WOOD.darkened(0.15) if ship else STONE
	match kind:
		"wall":
			out.box(Vector3(SIDE + 0.2, WALL + 0.5, 0.2), Vector3(0, WALL / 2.0 - 0.25, 0), stuff)
		"window":
			out.box(Vector3(SIDE + 0.2, 1.0, 0.2), Vector3(0, 0.0, 0), stuff)
			out.box(Vector3(SIDE + 0.2, 0.15, 0.2), Vector3(0, WALL - 0.075, 0), stuff)
			for x: float in [-0.7, 0.0, 0.7]:
				out.box(Vector3(0.12, 0.6, 0.12), Vector3(x, 0.8, 0), DARK_WOOD)
		"door", "open_door":
			for x: float in [-0.72, 0.72]:
				out.box(Vector3(0.16, WALL + 0.5, 0.24), Vector3(x, WALL / 2.0 - 0.25, 0), DARK_WOOD)
			if kind == "door":
				out.box(Vector3(1.28, WALL - 0.05, 0.08), Vector3(0, WALL / 2.0, 0), WOOD)
			else:
				out.box(Vector3(0.08, WALL - 0.05, 1.28), Vector3(-0.6, WALL / 2.0, 0.66), WOOD)
		"rail":
			for x: float in [-0.65, 0.0, 0.65]:
				out.box(Vector3(0.09, 0.75, 0.09), Vector3(x, 0.37, 0), DARK_WOOD)
			out.box(Vector3(SIDE, 0.09, 0.12), Vector3(0, 0.75, 0), WOOD)
		_:
			out.box(Vector3(SIDE, 1.0, 0.3), Vector3(0, 0.2, 0), stuff)
	return out.mesh()


## A ladder or stairs one metre long, from the origin along -z; it is stretched to its place.
static func way(name: String) -> Mesh:
	var key := "way/" + name
	if not _made.has(key):
		var out := Builder.new()
		var half := 0.25 if name.contains("ladder") else 0.55
		for x: float in [-half, half]:
			out.box(Vector3(0.08, 0.1, 1.0), Vector3(x, 0, -0.5), DARK_WOOD)
		for step in 8:
			out.box(Vector3(half * 2.0, 0.07, 0.05 if half < 0.5 else 0.12), Vector3(0, 0.03, -0.06 - step * 0.125), WOOD)
		_made[key] = out.mesh()
	return _made[key]
