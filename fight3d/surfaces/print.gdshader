// A footprint in sand: the beach once more, with a dent in it. The colour is the ground's, and
// INSTANCE_CUSTOM says how far the print is from the water's edge and which foot it is.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled, depth_draw_never;

#include "res://light/light.gdshaderinc"
#include "res://surfaces/beach.gdshaderinc"

uniform float tide = 1.0;
uniform float side = 1.5;
uniform float line_strength : hint_range(0.0, 1.0) = 0.5;

varying vec3 place;
varying vec3 to_eye;
varying vec3 across;  // the ways its x, y and z lie in the world
varying vec3 up;
varying vec3 along;
varying vec3 facing;
varying vec2 at;  // in metres from the middle of the foot, the toes at -y
varying float inland;
varying vec3 paint;
varying float rough;

/// How far out from the middle of a boot's sole or heel a place is, 1 at their edge.
float _out(vec2 p) {
	p.x -= 0.9 * p.y * p.y;
	float sole = length((p - vec2(0.0, -0.045)) / vec2(0.052, 0.095));
	float heel = length((p - vec2(0.0, 0.085)) / vec2(0.040, 0.050));
	float nearer = clamp(0.5 + 1.2 * (heel - sole), 0.0, 1.0);
	return mix(heel, sole, nearer) - 0.40 * nearer * (1.0 - nearer);
}

/// How deep the sand is pressed in there, 0 to 1, with a low rim round it.
float _dent(float to) {
	return 1.0 - smoothstep(0.55, 1.10, to) - 0.28 * smoothstep(0.95, 1.25, to) * (1.0 - smoothstep(1.25, 1.65, to));
}

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
	up = normalize((MODEL_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
	across = normalize((MODEL_MATRIX * vec4(1.0, 0.0, 0.0, 0.0)).xyz);
	along = normalize((MODEL_MATRIX * vec4(0.0, 0.0, 1.0, 0.0)).xyz);
	at = VERTEX.xz * vec2(INSTANCE_CUSTOM.y, 1.0);
	inland = INSTANCE_CUSTOM.x;
}

void fragment() {
	Beach here = beach(from_corner(COLOR.rgb), place.xz, inland, 1.0, tide);
	float to = _out(at);
	float dent = _dent(to);
	vec2 lean = vec2(_dent(_out(at + vec2(0.004, 0.0))) - dent, _dent(_out(at + vec2(0.0, 0.004))) - dent) / 0.004 * 0.016;
	paint = here.paint * (1.0 - 0.22 * max(dent, 0.0)) * (1.0 - line_strength * square_line(place.xz, side));
	rough = here.rough;
	facing = normalize(up + across * lean.x + along * lean.y - vec3(here.lean.x, 0.0, here.lean.y));
	ALBEDO = vec3(1.0);
	ALPHA = (1.0 - smoothstep(1.35, 1.65, to)) * smoothstep(REACH + 0.05, REACH + 0.3, inland);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		Surface s = Surface(paint, normalize(facing), place, 1.0, rough, 0.0, 0.0, 0.0, 0.0, vec3(0.0));
		DIFFUSE_LIGHT += dithered(lit(s, Extra(vec4(0.0), vec3(0.0), vec3(0.0, 1.0, 0.0), 0.0), to_eye, LIGHT_COLOR / PI, ATTENUATION), FRAGCOORD.xy);
	}
}
