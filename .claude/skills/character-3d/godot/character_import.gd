@tool
extends EditorScenePostImport
## Godot runs this on every character it imports (see [importer_defaults] in project.godot). It makes the
## standing moves loop, gives the figure the setting's shading, and adds places to hold things and a shape to click.

const LOOPS := ["idle", "guard", "walk", "run"]
const HOLDS := {"RightGrip": "RightHeld", "LeftGrip": "LeftHeld", "Head": "HeadWorn", "UpperChest": "BackWorn", "Hips": "BeltWorn"}


func _post_import(scene: Node) -> Object:
	var style: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://style.json"))
	preload("res://look.gd").apply(scene, style["shader"])
	var ap: AnimationPlayer = scene.find_child("AnimationPlayer", true, false)
	var sk: Skeleton3D = scene.find_child("Skeleton3D", true, false)
	if ap == null or sk == null:
		return scene  # a weapon or a prop
	for a in LOOPS:
		if ap.has_animation(a):
			ap.get_animation(a).loop_mode = Animation.LOOP_LINEAR
	for bone in HOLDS:
		if sk.find_bone(bone) >= 0:
			var hold := BoneAttachment3D.new()
			hold.name = HOLDS[bone]
			sk.add_child(hold)
			hold.owner = scene
			hold.bone_name = bone
	var mesh: MeshInstance3D = scene.find_children("*", "MeshInstance3D", true, false)[0]
	var tall := mesh.get_aabb().end.y
	var wide := sk.get_bone_global_rest(sk.find_bone("LeftUpperArm")).origin.x
	var body := StaticBody3D.new()  # one square on the board; never steers the moves
	body.name = "Body"
	var shape := CollisionShape3D.new()
	shape.name = "Shape"
	var capsule := CapsuleShape3D.new()
	capsule.radius = clampf(wide * 1.5, 0.2, 0.7)
	capsule.height = maxf(tall, capsule.radius * 2.0)
	shape.shape = capsule
	shape.position.y = capsule.height / 2.0
	scene.add_child(body)
	body.add_child(shape)
	body.owner = scene
	shape.owner = scene
	return scene
