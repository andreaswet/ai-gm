// The ground: its colour comes with the mesh, and faint lines show the squares. The alpha is how
// much of the board is left: past its rim the ground fades into the air around it.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled;

#include "light/light.gdshaderinc"
#include "surfaces/beach.gdshaderinc"

uniform float side = 1.5;
uniform float line_strength : hint_range(0.0, 1.0) = 0.5;
uniform float tide = 0.0;  // 1 where the sea runs up the shore

varying vec3 place;
varying vec3 to_eye;
varying vec3 paint;
varying vec3 facing;
varying float board;
varying float above;  // the water, in metres
varying float inland;  // from the water's edge, in metres
varying float sandy;
varying float rough;

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
	above = UV2.x;
	inland = UV2.y;
	sandy = UV.x;
}

void fragment() {
	board = COLOR.a;
	float line = square_line(place.xz, side) * step(0.999, board) * step(0.0, above);  // under water they are drawn on the water
	Beach here = beach(from_corner(COLOR.rgb), place.xz, inland, sandy, tide * step(0.0, above));
	paint = here.paint * (1.0 - line_strength * line);
	rough = mix(0.95, here.rough, step(0.0, above));
	facing = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	facing = mix(facing, vec3(0.0, 1.0, 0.0), 0.7 * smoothstep(0.05, -0.15, above));  // under water the sun comes down steeply
	facing -= vec3(here.lean.x, 0.0, here.lean.y);
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		Surface s = Surface(paint, normalize(facing), place, 1.0, rough, 0.0, 0.0, 0.0, 0.0, vec3(0.0));
		// The bend at the water's surface brings the sun down steeply, so the shore shades little there.
		float seen = mix(ATTENUATION, 1.0, 0.8 * (1.0 - smoothstep(-0.5, -0.05, above)));
		vec3 c = lit(s, Extra(vec4(0.0), vec3(0.0), vec3(0.0, 1.0, 0.0), 0.0), to_eye, LIGHT_COLOR / PI, seen);
		vec3 around = graded(air(-normalize(to_eye)));
		DIFFUSE_LIGHT += dithered(mix(around, c, board), FRAGCOORD.xy);
	}
}
