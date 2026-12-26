// The ground: its colour comes with the mesh, and faint lines show the squares. The alpha is how
// much of the board is left: past its rim the ground fades into the air around it.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled;

#include "light/light.gdshaderinc"

uniform float side = 1.5;
uniform float line_strength : hint_range(0.0, 1.0) = 0.5;

varying vec3 place;
varying vec3 to_eye;
varying vec3 paint;
varying vec3 facing;
varying float board;
varying float wet;
varying float above;  // the water, in metres

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
	above = UV2.x;
}

void fragment() {
	vec2 into = abs(fract(place.xz / side) - 0.5);
	float rim = 0.5 - max(into.x, into.y);
	float soft = max(fwidth(rim), 0.004);
	board = COLOR.a;
	float line = (1.0 - smoothstep(0.008, 0.008 + soft * 1.5, rim)) * step(0.999, board) * step(0.0, above);  // under water they are drawn on the water
	paint = from_corner(COLOR.rgb) * (1.0 - line_strength * line);
	wet = 1.0 - smoothstep(0.02, 0.14, above + (_cloud(place.xz * 1.7) - 0.5) * 0.10);
	paint *= mix(vec3(1.0), mix(vec3(0.62, 0.56, 0.50), vec3(0.88), smoothstep(0.0, -0.25, above)), wet);  // under water it looks pale again
	facing = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		Surface s = Surface(paint, normalize(facing), place, 1.0, mix(0.95, 0.35, wet * step(0.0, above)), 0.0, 0.0, 0.0, 0.0, vec3(0.0));
		// The bend at the water's surface brings the sun down steeply, so the shore shades little there.
		float seen = mix(ATTENUATION, 1.0, 0.8 * (1.0 - smoothstep(-0.9, -0.2, above)));
		vec3 c = lit(s, Extra(vec4(0.0), vec3(0.0), vec3(0.0, 1.0, 0.0), 0.0), to_eye, LIGHT_COLOR / PI, seen);
		vec3 around = graded(air(-normalize(to_eye)));
		DIFFUSE_LIGHT += dithered(mix(around, c, board), FRAGCOORD.xy);
	}
}
