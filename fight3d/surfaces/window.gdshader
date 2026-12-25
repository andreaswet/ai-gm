// A window's panes. By day they mirror the sky. When the lamps are lit, a candle burns in some of
// the rooms, a little behind the glass, so its light moves as one looks past the frame.
shader_type spatial;
render_mode unshaded;
#include "burning.gdshaderinc"
#include "clouds.gdshaderinc"

uniform vec3 stained : source_color = vec3(0.0);  // a church window's own colour; black for clear glass

varying vec3 place;
varying float room;  // a number for each room, 0 to 1

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	room = UV2.y;
}

void fragment() {
	vec3 way = normalize(CAMERA_POSITION_WORLD - place);
	vec3 plain = normalize((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz);
	vec3 wavy = vec3(_cloud3(place * 7.0), _cloud3(place * 7.0 + 31.0), _cloud3(place * 7.0 + 57.0)) - 0.5;
	vec3 n = normalize(plain + wavy * 0.30);  // old glass is never flat
	vec3 inside = place - way / max(dot(way, plain), 0.35) * 0.55;
	float glimmer = _cloud3(inside * vec3(1.9, 2.3, 1.9) + room * 40.0) * 0.72 + _cloud3(inside * vec3(5.0, 3.6, 5.0) + 7.0) * 0.28;
	vec3 seen;
	vec3 stain = from_paint(stained);
	if (stain.r + stain.g + stain.b > 0.0) {
		seen = mix(stain * 0.07, stain * vec3(0.42, 0.34, 0.26) * (0.25 + 1.5 * glimmer * glimmer), light_lamps);
	} else {
		vec3 lit_room = mix(vec3(0.085, 0.028, 0.006), vec3(0.50, 0.215, 0.034), smoothstep(0.22, 0.62, glimmer));
		lit_room += vec3(0.50, 0.34, 0.10) * smoothstep(0.52, 0.80, glimmer);
		seen = mix(vec3(0.020, 0.017, 0.015), lit_room, step(0.42, room) * light_lamps);
	}
	vec3 back = reflect(-way, n);
	float mirror = 0.05 + 0.95 * pow(1.0 - max(dot(n, way), 0.0), 5.0);
	ALBEDO = shown(seen + air(vec3(back.x, abs(back.y), back.z)) * mirror);
}
