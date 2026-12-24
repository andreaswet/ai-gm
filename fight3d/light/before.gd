extends Node3D
## The light the view had until its overhaul began, kept to compare with. "/fight3d/test?light=before"
## shows it. It goes when the overhaul is done.


func _ready() -> void:
	var sun := DirectionalLight3D.new()
	sun.light_color = Color("fff0d6")
	sun.light_energy = 0.68
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.directional_shadow_max_distance = 90.0
	sun.shadow_normal_bias = 1.5
	sun.rotation = Vector3(deg_to_rad(-52), deg_to_rad(38), 0)
	add_child(sun)
	var air := Environment.new()
	air.background_mode = Environment.BG_CLEAR_COLOR
	air.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	air.ambient_light_color = Color("b9c6d6")
	air.ambient_light_energy = 0.4
	var world := WorldEnvironment.new()
	world.environment = air
	add_child(world)


func show_mood(_called: String) -> void:
	pass


func follow(_camera: Camera3D) -> void:
	pass
