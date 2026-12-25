extends Node3D
## What is drawn on the ground over the squares: a ring under everyone, and the ways and the
## squares in reach, only while something is picked or pointed at (issue #918).

const Ground := preload("res://ground.gd")
const Figure := preload("res://figure.gd")

const PARTY := Color("7fd0e8")
const FOE := Color("ff7a5c")
const ACTING := Color("ffd36b")
const EDGE := Color(0.08, 0.07, 0.1, 0.7)  # round rings and ways, so that they show on pale sand too
const EDGE_WIDTH := 0.03
const LIFT := 0.05  # above the ground, so the two never flicker

var _paints := {}
var _rings := {}
var _on_ground: Array[MeshInstance3D] = []


## Clears everything, then draws the rings. ``lit`` are the figures ringed as targets.
func rings(figures: Dictionary, actor: String, lit: Array) -> void:
	for old in get_children():
		remove_child(old)
		old.queue_free()
	for who: Figure in figures.values():
		if who.lying in ["down", "dead"]:
			continue
		var colour := ACTING if who.id == actor else PARTY if who.party else FOE
		_ring(who, 0.5, 0.58, colour, not who.party)
		if who.id == actor or who.id in lit:
			_ring(who, 0.65, 0.75, colour, not who.party)


## The squares one can walk to, tinted; ``ways`` is the fight data's reach.
func reach(ground: Ground, ways: Array) -> void:
	var points := PackedVector3Array()
	for way: Dictionary in ways:
		_tile(ground, Ground.parse(way.at), points)
	_draw(points, Color(PARTY, 0.3))


## The way along the squares of ``path``, and a tile where it ends.
func path(ground: Ground, squares: Array) -> void:
	var spots: Array[Vector3] = []
	for square: String in squares:
		spots.append(ground.place(Ground.parse(square)))
	_draw(_way(ground, squares, spots, 0.07 + EDGE_WIDTH), EDGE)
	_draw(_way(ground, squares, spots, 0.07), Color(ACTING, 0.9))
	var end := PackedVector3Array()
	_tile(ground, Ground.parse(squares[-1]), end)
	_draw(end, Color(ACTING, 0.5))
	_draw(_frame(ground, Ground.parse(squares[-1])), EDGE)


func _way(ground: Ground, squares: Array, spots: Array[Vector3], half: float) -> PackedVector3Array:
	var points := PackedVector3Array()
	for at in spots.size() - 1:
		var from := spots[at]
		var to := spots[at + 1]
		var flat := Vector3(to.x - from.x, 0, to.z - from.z)
		var side := flat.cross(Vector3.UP).normalized() * half
		var last := from
		for step in range(1, 7):
			var next := from.lerp(to, step / 6.0)
			if not (squares[at] as String).contains("/") and not (squares[at + 1] as String).contains("/"):
				next.y = ground.height_at(next.x, next.z)
			_quad(points, last - side, last + side, next + side, next - side)
			last = next
	return points


func _ring(who: Figure, inner: float, outer: float, colour: Color, broken: bool) -> void:
	if colour != EDGE:
		_ring(who, inner - EDGE_WIDTH, outer + EDGE_WIDTH, EDGE, broken)
	var key := [inner, broken]
	if not _rings.has(key):
		var points := PackedVector3Array()
		for step in 40:
			if broken and step % 10 >= 7:  # a foe's ring has gaps: colour isn't all that tells
				continue
			var from := Vector3(cos(step * TAU / 40), 0, sin(step * TAU / 40))
			var to := Vector3(cos((step + 1) * TAU / 40), 0, sin((step + 1) * TAU / 40))
			_quad(points, from * inner, from * outer, to * outer, to * inner)
		_rings[key] = _mesh(points)
	var ring := MeshInstance3D.new()
	ring.mesh = _rings[key]
	ring.material_override = _paint(colour, colour != EDGE)
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(ring)
	# It follows the figure without turning or tipping with it.
	var tie := RemoteTransform3D.new()
	tie.update_rotation = false
	tie.update_scale = false
	tie.position.y = LIFT + 0.03
	who.add_child(tie)
	tie.remote_path = tie.get_path_to(ring)
	ring.tree_exited.connect(tie.queue_free)


## The edge of a square's tile.
func _frame(ground: Ground, square: Vector3i) -> PackedVector3Array:
	var points := PackedVector3Array()
	for tile: Array in [[0.03, 0.06, 0.03, 0.97], [0.94, 0.97, 0.03, 0.97], [0.06, 0.94, 0.03, 0.06], [0.06, 0.94, 0.94, 0.97]]:
		_patch(ground, square, tile, points)
	return points


## A square's tile, lying on its slopes.
func _tile(ground: Ground, square: Vector3i, points: PackedVector3Array) -> void:
	_patch(ground, square, [0.06, 0.94, 0.06, 0.94], points)


## A part of a square, from west to east and from north to south, each from 0 to 1. It is cut where
## the ground's own mesh is, or it would run through a slope.
func _patch(ground: Ground, square: Vector3i, part: Array, points: PackedVector3Array) -> void:
	var at := func(u: float, v: float) -> Vector3:
		var x := (square.x + u) * Ground.SIDE
		var z := (square.y + v) * Ground.SIDE
		return Vector3(x, ground.top(square) if square.z else ground.height_at(x, z), z)
	var across := _cuts(part[0], part[1])
	var down := _cuts(part[2], part[3])
	for u in across.size() - 1:
		for v in down.size() - 1:
			_quad(points, at.call(across[u], down[v]), at.call(across[u + 1], down[v]), at.call(across[u + 1], down[v + 1]), at.call(across[u], down[v + 1]))


func _cuts(from: float, to: float) -> Array:
	var between := range(1, Ground.CELLS).map(func(cell: int) -> float: return float(cell) / Ground.CELLS)
	return [from] + between.filter(func(cut: float) -> bool: return cut > from and cut < to) + [to]


func _quad(points: PackedVector3Array, a: Vector3, b: Vector3, c: Vector3, d: Vector3) -> void:
	points.append_array([a, b, c, a, c, d])


func _mesh(points: PackedVector3Array) -> ArrayMesh:
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = points
	var out := ArrayMesh.new()
	out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return out


func _draw(points: PackedVector3Array, colour: Color) -> void:
	if points.is_empty():
		return
	var out := MeshInstance3D.new()
	out.mesh = _mesh(points)
	out.position.y = LIFT
	out.material_override = _paint(colour, false)
	out.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(out)


## A flat colour. ``through`` shows it faintly through whatever stands before it too.
func _paint(colour: Color, through: bool) -> StandardMaterial3D:
	var key := [colour, through]
	if not _paints.has(key):
		var paint := StandardMaterial3D.new()
		paint.albedo_color = colour
		paint.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		paint.cull_mode = BaseMaterial3D.CULL_DISABLED
		paint.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		paint.render_priority = 0 if colour == EDGE else 1
		if through:
			var faint: StandardMaterial3D = paint.duplicate()
			faint.albedo_color.a = 0.3
			faint.no_depth_test = true
			paint.next_pass = faint
		_paints[key] = paint
	return _paints[key]
