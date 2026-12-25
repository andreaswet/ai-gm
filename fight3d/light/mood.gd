class_name Mood
extends Resource
## The light of one time of day, as an artist would set it. The .tres files beside this are the
## ones there are; light.gd puts one in place.

@export_group("Sun or moon")
@export var sun := Color(1.0, 0.86, 0.66)
@export_range(0.0, 4.0) var strength := 1.0
@export_range(-180.0, 180.0) var from := 60.0  ## Degrees it is turned to the right of the camera's first view.
@export_range(5.0, 90.0) var height := 40.0  ## Degrees above the horizon.
@export_range(0.0, 1.0) var clouds := 0.0  ## How much of it the shadow of a cloud takes.
@export_range(0.0, 4.0) var softness := 0.8  ## Its size in the sky in degrees: a desktop's shadows blur with it.
@export_group("Shade")
@export var sky := Color(0.45, 0.6, 0.8)  ## What lights the shade from above.
@export var ground := Color(0.5, 0.42, 0.33)  ## What the ground throws back up.
@export_range(0.5, 2.0) var rich_shade := 1.2  ## How much richer colours are in the shade.
@export_group("Air")
@export var haze := Color(0.75, 0.82, 0.85)
@export_range(0.0, 0.05) var thickness := 0.002
@export var glow := Color(0.4, 0.3, 0.18)  ## Added to the air towards the sun.
@export_range(0.0, 1.0) var warm_edge := 0.4  ## How much of it colours the edge of a shadow.
@export var below := Color(0.1, 0.09, 0.08)  ## Around the board, seen from above.
@export_group("In a fight")
@export_range(0.0, 1.0) var calm := 0.05  ## How far strong colours step back where people fight.
@export_range(0.0, 1.0) var calm_away := 0.14  ## And away from there.
@export_range(0.0, 1.0) var light_away := 0.97  ## How much of its light a place keeps away from the fight.
@export_range(0.5, 2.0) var people_rich := 1.35  ## How much richer the colours of people are.
@export_range(0.5, 3.0) var people_light := 1.0  ## How much more light falls on people than on the rest.
@export_group("Finished places")
@export_range(0.0, 2.0) var lamps := 0.0  ## How bright lamps are.
@export_range(0.0, 1.0) var known := 0.0  ## The light worked out beforehand: 0 the day's, 1 the night's.
@export_range(0.0, 2.0) var known_light := 1.0  ## How much of it there is.
@export_group("Grading")
@export_range(0.2, 3.0) var exposure := 1.0
@export_range(0.5, 2.0) var contrast := 1.08
@export_range(0.0, 2.0) var richness := 1.08
