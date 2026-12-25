// What a finished place is made of: painted wood, stone, cloth and leaves. The marks in the corners
// of its shapes say where it is sheltered, worn and dirty, and how much light gets there from
// around it and from the lamps, worked out beforehand (D-361). README.md says how they are packed.
//
// A shader that includes this may first define one of
//   SEE_THROUGH  it is cut out where its picture is thin
//   LAID_ON      a mark on something else, as thin as its picture
//   THREE_SIDES  rock, painted from three sides
//   TURF         ground where grass grows

#include "res://light/light.gdshaderinc"

group_uniforms paint;
uniform sampler2D picture : source_color, filter_linear_mipmap_anisotropic, repeat_enable, hint_default_white;
uniform sampler2D slopes : filter_linear_mipmap_anisotropic, repeat_enable;  // red and green: how it leans; blue: how high it is
uniform float relief : hint_range(0.0, 2.0) = 0.0;  // how much of the slopes shows
uniform vec3 colour : source_color = vec3(1.0);
uniform float tint_range = 0.45;  // how far one board or stone differs from the next
uniform vec3 hue = vec3(0.03, 0.0, -0.04);  // and which way its colour goes then
uniform vec3 shade_hue = vec3(1.0);  // how this paint keeps its hue where only the blue sky lights it
uniform vec3 lamp_hue = vec3(1.0);  // and under a yellow lamp
group_uniforms age;
uniform vec3 worn : source_color = vec3(0.62, 0.55, 0.45);  // what shows where the paint is gone
uniform float wear = 0.8;
uniform vec3 dirt : source_color = vec3(0.24, 0.21, 0.15);
uniform float grime = 0.8;
uniform float leaf : hint_range(0.0, 1.0) = 0.0;  // 1: the mark for wear says how old it is
uniform vec3 yellowed : source_color = vec3(0.74, 0.65, 0.27);
uniform vec3 withered : source_color = vec3(0.53, 0.39, 0.25);
group_uniforms surface;
uniform float roughness = 0.85;
uniform float metal = 0.0;
uniform vec3 through : source_color = vec3(0.0);  // the light that a leaf or a sail lets through
uniform float lets_in = 0.0;
uniform float glows = 0.0;  // a lamp's panes: the mark for the tint says how near the flame is
#ifdef THREE_SIDES
uniform float across = 9.0;  // metres that the picture covers
#endif
#ifdef TURF
uniform sampler2D turf : source_color, filter_linear_mipmap_anisotropic, repeat_enable, hint_default_white;
uniform sampler2D turf_slopes : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 turf_colour : source_color = vec3(0.93, 0.86, 0.72);
uniform vec3 soil_colour : source_color = vec3(0.70, 0.71, 0.76);
#endif

varying vec3 place;
varying vec3 to_eye;
varying vec4 marks;  // how sheltered, tint, wear, grime
varying float joint;  // 0 on a board, 1, 2, 3 down into the gap beside it
varying vec3 around;
varying vec3 lamps;
varying vec3 lamps_from;
varying vec3 from_around;
varying vec3 from_lamps;
varying vec3 paint;
varying vec3 facing;
varying vec3 surface;
varying float old;

/// The browser's renderer hands a mesh's own numbers on only as whole floats, so three marks
/// travel in each.
vec3 _three(float v) {
	return vec3(mod(v, 256.0), mod(floor(v / 256.0), 256.0), floor(v / 65536.0)) / 255.0;
}

float _speck3(vec3 p) {
	return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453);
}

float _cloud3(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	vec4 near = vec4(_speck3(i), _speck3(i + vec3(1, 0, 0)), _speck3(i + vec3(0, 1, 0)), _speck3(i + vec3(1, 1, 0)));
	vec4 far = vec4(_speck3(i + vec3(0, 0, 1)), _speck3(i + vec3(1, 0, 1)), _speck3(i + vec3(0, 1, 1)), _speck3(i + vec3(1, 1, 1)));
	vec4 both = mix(near, far, f.z);
	vec2 rows = mix(both.xz, both.yw, f.x);
	return mix(rows.x, rows.y, f.y);
}

/// The light of the open sky and the ground on something that faces this way.
vec3 _open(float up) {
	up = up * 0.5 + 0.5;
	return mix(light_ground * 0.6, light_sky, up * up * (3.0 - 2.0 * up));
}

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
	joint = floor(UV2.x * 0.5 + 0.01);  // a compressed mesh gives a clean corner a hair less than 0
	marks = vec4(_three(CUSTOM0.x), max(UV2.x - 2.0 * joint, 0.0));
	vec3 day = _three(CUSTOM0.y);
	vec3 night = _three(CUSTOM0.z);
	around = mix(day * day * 2.0, night * night, light_known);
	lamps = _three(CUSTOM0.w);
	lamps *= lamps * 16.0 * light_lamps;
	lamps_from = lamp_way(place);
}

void fragment() {
	// A gap narrower than a pixel would come and go in dots. There the board's own light and marks
	// run on over it: they lie in a straight line from the gap's, in the same triangle.
	vec4 mark = marks;
	vec3 known = around;
	vec3 flat_way = NORMAL;
	vec3 lamplight = lamps;
	vec2 deeper = vec2(dFdx(joint), dFdy(joint));
	float steep = dot(deeper, deeper);
	vec4 mark_x = dFdx(marks), mark_y = dFdy(marks);
	vec3 known_x = dFdx(around), known_y = dFdy(around);
	vec3 way_x = dFdx(NORMAL), way_y = dFdy(NORMAL);
	vec3 lamps_x = dFdx(lamps), lamps_y = dFdy(lamps);
	if (steep > 0.02) {
		vec2 back = deeper * joint / steep * smoothstep(0.25, 0.9, sqrt(steep));
		mark = clamp(mark - mark_x * back.x - mark_y * back.y, 0.0, 1.0);
		known = max(known - known_x * back.x - known_y * back.y, 0.0);
		lamplight = max(lamplight - lamps_x * back.x - lamps_y * back.y, 0.0);
		flat_way = normalize(flat_way - way_x * back.x - way_y * back.y);
	}
	float open = mark.r;
	float tint = mark.g - 0.5;

	// The picture, and how its surface leans.
	float close = relief * smoothstep(420.0, 60.0, length(to_eye));
	vec3 n = flat_way;
	vec3 fine = vec3(0.5);
#ifdef THREE_SIDES
	vec3 side = pow(abs((INV_VIEW_MATRIX * vec4(flat_way, 0.0)).xyz), vec3(5.0));
	side /= side.x + side.y + side.z;
	vec2 on_x = place.zy / across, on_z = place.xy / across + 0.37, on_y = place.xz / across + 0.71;
	vec4 found = texture(picture, on_x) * side.x + texture(picture, on_z) * side.z + texture(picture, on_y) * side.y;
	if (relief > 0.0) {
		vec3 x = texture(slopes, on_x).rgb, z = texture(slopes, on_z).rgb, y = texture(slopes, on_y).rgb;
		fine = x * side.x + z * side.z + y * side.y;
		vec2 lx = x.rg * 2.0 - 1.0, lz = z.rg * 2.0 - 1.0, ly = y.rg * 2.0 - 1.0;
		vec3 lean = vec3(0.0, lx.y, lx.x) * side.x + vec3(lz, 0.0) * side.z + vec3(ly.x, 0.0, ly.y) * side.y;
		n = normalize(n + (VIEW_MATRIX * vec4(lean * close, 0.0)).xyz);
	}
#else
	vec4 found = texture(picture, UV);
	if (relief > 0.0) {
		fine = texture(slopes, UV).rgb;
	}
#endif
#ifdef SEE_THROUGH
	if (found.a < 0.4) {
		discard;
	}
#endif
#ifdef LAID_ON
	ALPHA = found.a;
#endif
	vec3 c = from_paint(found.rgb) * from_paint(colour);
#ifdef TURF
	vec3 grass = texture(turf, UV * 0.66).rgb;
	vec3 grass_fine = texture(turf_slopes, UV * 0.66).rgb;
	float ragged = (_cloud3(place * 2.3) - 0.5) * 0.55 + (_cloud3(place * 8.0) - 0.5) * 0.45 + (grass_fine.b - 0.5) * 0.6;
	c = mix(c, c * from_paint(soil_colour) * 1.15, smoothstep(0.30, 0.70, mark.g + ragged * 0.6));
	float lawn = smoothstep(0.42, 0.58, mark.b + ragged * 0.75);
	c *= 1.0 - 0.30 * smoothstep(0.26, 0.44, mark.b + ragged * 0.75) * (1.0 - lawn);
	vec3 patches = mix(vec3(1.04, 0.98, 0.82), vec3(0.80, 0.92, 0.80), smoothstep(0.35, 0.65, _cloud3(place * 0.42 + 3.0)));
	c = mix(c, from_paint(grass) * from_paint(turf_colour) * patches, lawn);
	fine = mix(fine, grass_fine, lawn);
#endif
#ifndef THREE_SIDES
	vec2 lean = (fine.rg * 2.0 - 1.0) * close;
	vec3 px = dFdx(VERTEX), py = dFdy(VERTEX);
	vec2 ux = dFdx(UV), uy = dFdy(UV);
	float turn = sign(ux.x * uy.y - ux.y * uy.x);
	vec3 along = (px * uy.y - py * ux.y) * turn;
	along -= n * dot(n, along);
	along /= max(length(along), 1e-20);
	vec3 aside = cross(n, along);
	aside *= dot(aside, (py * ux.x - px * uy.x) * turn) < 0.0 ? -1.0 : 1.0;
	n = normalize(n + along * lean.x + aside * lean.y);
#endif
	float turned = dot(n, VIEW);
	if (turned < 0.12) {
		n = normalize(n + VIEW * (0.12 - turned));
	}

	// Each board its own tint, then the wear, the dirt and a leaf's age.
	float high = fine.b;
	float big = _cloud3(place * 0.55) * 0.6 + _cloud3(place * 1.7 + 9.0) * 0.4;
	c *= (1.0 + tint * tint_range * 2.0) * (1.0 + hue * tint * 4.0) * (0.88 + 0.24 * big);
	float bare = smoothstep(0.42, 0.85, mark.b * wear + (high - 0.5) * 0.7 + (big - 0.5) * 0.7);
	c = mix(c, from_paint(worn) * (0.8 + 0.4 * high), bare * 0.65 * (1.0 - leaf));
	float dirty = smoothstep(0.25, 0.95, mark.a * grime + (0.5 - high) * 0.5 + (big - 0.5) * 0.5 + (1.0 - open) * 0.35 * grime);
	c = mix(c, c * from_paint(dirt) * 2.6, dirty * 0.8);
	old = 0.0;
	if (leaf > 0.5) {
		float age = mark.b + (_cloud3(place * vec3(9.0, 4.0, 9.0)) - 0.5) * 0.16 * smoothstep(0.02, 0.2, mark.b);
		float light_ = clamp(dot(found.rgb, vec3(0.3, 0.6, 0.1)) * 2.0, 0.55, 1.35) * (1.0 + tint * 0.8);
		c = mix(c, from_paint(yellowed) * light_, smoothstep(0.10, 0.50, age) * 0.86);
		c = mix(c, from_paint(withered) * light_, smoothstep(0.50, 0.85, age) * 0.95);
		old = smoothstep(0.35, 0.8, mark.b);
	}

	// The light from around was worked out for the shape. The picture's own slopes turn it, but a
	// steep brush stroke on an underside must not catch the whole blue sky.
	facing = (INV_VIEW_MATRIX * vec4(n, 0.0)).xyz;
	vec3 plain = (INV_VIEW_MATRIX * vec4(flat_way, 0.0)).xyz;
	vec3 shape_gets = _open(plain.y);
	from_around = known * clamp(_open(facing.y) / max(shape_gets, vec3(0.02)), vec3(0.4), vec3(1.7));
	surface = vec3(clamp(open * (0.75 + 0.35 * high), 0.0, 1.0), roughness + bare * 0.08, metal);
	if (glows > 0.0) {
		float middle = max(dot(normalize(plain.xz + 1e-5), normalize(to_eye.xz + 1e-5)), 0.0);
		middle *= middle;
		vec3 flame = mix(vec3(1.0, 0.46, 0.10), vec3(1.0, 0.92, 0.42), mark.g * mark.g * middle);
		surface.r = 1.0;
		from_around = shape_gets * 0.75 + flame * glows * light_lamps * mark.g * (0.45 + 0.85 * middle) * (0.8 + 0.4 * high);
	}
	from_around *= shade_hue;
	float blue = smoothstep(0.0, 0.6, (max(c.g, c.b) - c.r) / (max(c.g, c.b) + 0.01));  // only as far as the paint is still there
	from_lamps = lamplight * mix(vec3(1.0), lamp_hue, blue);
	paint = c;
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		vec3 shines_in = from_paint(through) * (light_known > 0.5 && light_lamps > 1.2 ? 0.35 : 1.0) * (1.0 - 0.7 * old);
		Surface s = Surface(paint, normalize(facing), place, surface.r, surface.g, surface.b, 0.0, 0.0, 0.0, shines_in);
		Extra e = Extra(vec4(from_around, 1.0), from_lamps, normalize(lamps_from), lets_in);
		DIFFUSE_LIGHT += dithered(lit(s, e, to_eye, LIGHT_COLOR / PI, ATTENUATION), FRAGCOORD.xy);
	}
}
