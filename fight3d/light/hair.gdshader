// Hair made of strips that hold a picture of many hairs. Light runs along a hair and around it, so
// it shines in bands across the hair, not in spots, and glows where the sun stands behind it.
//
// What a hair model brings (see README.md): in its pictures the roots are below and the tips above.
// Colour, alpha: how much of the texel is hair. Surface, red: how open a hair lies between its
// neighbours. Green: how rough it is, around 0.5 and a little different for each hair.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled, alpha_to_coverage;

#include "light.gdshaderinc"

group_uniforms paint;
uniform vec3 tint : source_color = vec3(1.0);
// No sharper filter than this: it picks single hairs and leaves rows of dots.
uniform sampler2D colour_map : source_color, filter_linear_mipmap, repeat_enable, hint_default_white;
uniform float corners : hint_range(0.0, 1.0) = 1.0;  // how much the colours in the mesh count
uniform bool corners_are_light = false;  // as in painted.gdshaderinc
uniform sampler2D surface_map : filter_linear_mipmap, repeat_enable, hint_default_white;
group_uniforms hair;
uniform float shine : hint_range(0.0, 1.0) = 0.3;  // the pale band
uniform float glow : hint_range(0.0, 1.0) = 0.6;  // the light that comes through from behind
uniform float roughness : hint_range(0.1, 1.0) = 0.6;  // how wide the bands are
uniform float unruly : hint_range(0.0, 2.0) = 1.0;  // how much one hair lies differently from the next
group_uniforms figure;
uniform float rim : hint_range(0.0, 1.0) = 0.0;  // as in painted.gdshaderinc

const float SHIFT = 0.035;  // the scales of a hair move its bands by this much
const float MIRROR = 0.04;  // the light a hair throws back where it is seen from the front

varying vec3 place;
varying vec3 to_eye;
varying vec3 along;  // from root to tip, in the world
varying vec3 paint;
varying vec3 outward;
varying vec2 lies;  // how open, and how rough

float speck(vec3 p) {
	p = fract(floor(p) * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float bell(float wide, float x) {
	return exp(-0.5 * x * x / (wide * wide)) / (2.5066283 * wide);
}

float mirrored(float facing) {
	return MIRROR + (1.0 - MIRROR) * pow(clamp(1.0 - facing, 0.0, 1.0), 5.0);
}

/// The bands of one light on a hair that runs along `t`, after Marschner and others (2003) and Karis
/// (2016): the pale one, the glow of a light behind it, and the coloured one nearer to the roots.
vec3 bands(vec3 t, vec3 way, vec3 to_light, vec3 c, float rough) {
	c = clamp(c, vec3(0.001), vec3(0.99));
	float sin_l = clamp(dot(t, to_light), -1.0, 1.0);
	float sin_v = clamp(dot(t, way), -1.0, 1.0);
	float cos_d = max(cos(0.5 * abs(asin(sin_v) - asin(sin_l))), 0.01);
	vec3 l = to_light - sin_l * t;
	vec3 v = way - sin_v * t;
	float around = clamp(dot(l, v) * inversesqrt(dot(l, l) * dot(v, v) + 0.0001), -1.0, 1.0);
	float half_around = sqrt(0.5 + 0.5 * around);
	float wide = rough * rough;
	float tilt = sin_l + sin_v;

	vec3 pale = mix(vec3(1.0), sqrt(c), 0.7) * bell(wide, tilt + 2.0 * SHIFT) * 0.5 * half_around;
	pale *= mirrored(max(sqrt(clamp(0.5 + 0.5 * dot(way, to_light), 0.0, 1.0)), 0.6)) * shine;  // a light far behind would sparkle

	float bent = 1.0 / (1.19 / cos_d + 0.36 * cos_d);
	float h = clamp(half_around * (1.0 + bent * (0.6 - 0.8 * around)), 0.0, 1.0);
	float enters = 1.0 - mirrored(cos_d * sqrt(1.0 - h * h));
	vec3 through = pow(c, vec3(0.5 * sqrt(max(1.0 - h * h * bent * bent, 0.0)) / cos_d));
	through *= bell(wide * 0.5, tilt - SHIFT) * exp(-3.65 * around - 3.98) * enters * enters * glow;

	float f = mirrored(cos_d * 0.5);
	vec3 coloured = pow(c, vec3(0.8 / cos_d)) * bell(wide * 2.0, tilt - 4.0 * SHIFT);
	coloured *= exp(17.0 * around - 16.78) * (1.0 - f) * (1.0 - f) * f;
	return (pale + through + coloured) * sqrt(1.0 - sin_l * sin_l) * PI;
}

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
	along = (MODEL_MATRIX * vec4(BINORMAL, 0.0)).xyz;
}

void fragment() {
	vec4 found = texture(colour_map, UV);
	// Close by, the edge of a hair is as sharp as the screen allows. Further off a point of the screen
	// holds hairs and gaps, and gets as much hair as there is on average, so that hair never thins.
	// Strips behind each other hide each other's gaps less than real hairs do: 0.35 and 1.4 make up for it.
	float edge = (found.a - 0.35) / max(fwidth(found.a), 0.0001) + 0.5;
	float share = clamp(mix(edge, found.a * 1.4, clamp(textureQueryLod(colour_map, UV).y + 0.5, 0.0, 1.0)), 0.0, 1.0);
	// A strip keeps out only part of the light, so thin hair glows and thick hair is still dark.
	// Godot would sharpen every edge once more, to a single point's width, and turn a thin hair into a
	// row of dots. It divides by no less than 0.0001, so a share as small as that stays as it is.
	ALPHA = (IN_SHADOW_PASS ? step(0.5, share) * step(speck(vec3(FRAGCOORD.xy, VERTEX.z * 1000.0)), 0.6) : share) * 0.0001;
	ALPHA_SCISSOR_THRESHOLD = 0.0;
	ALPHA_ANTIALIASING_EDGE = 0.00005;
	ALPHA_TEXTURE_COORDINATE = vec2(0.0);
	paint = from_paint(found.rgb) * from_paint(tint);
	paint *= mix(vec3(1.0), corners_are_light ? COLOR.rgb : from_corner(COLOR.rgb), corners);
	lies = texture(surface_map, UV).rg;
	outward = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		vec3 way = normalize(to_eye);
		vec3 lock = normalize(outward);
		vec3 t = normalize(along);
		// A hair is round and always shows the side that faces the eye. The lock it lies in has a shape.
		vec3 facing = normalize(way - t * dot(way, t) + 0.0001);
		vec3 n = normalize(mix(facing, lock, 0.8));
		t = normalize(t + facing * (lies.y - 0.5) * unruly);
		float person = step(0.001, rim);
		float more = mix(kept_light(place), light_fight.w, person);
		vec3 sun = LIGHT_COLOR / PI * more;
		float clear = ATTENUATION * through_clouds(place);
		vec3 lamps = lamp_light(place);
		lamps /= 1.0 + max(lamps.r, max(lamps.g, lamps.b)) / 3.5;
		vec3 lamp = lamp_way(place);
		float up = n.y * 0.5 + 0.5;
		vec3 around = mix(light_ground, light_sky, up * up * (3.0 - 2.0 * up));
		around += light_glow.rgb * 0.16 * (dot(n, normalize(vec3(light_sun.x, 0.15, light_sun.z))) * 0.5 + 0.5);

		// Hairs pass light on to each other: it reaches further round than on skin, and what gets into
		// the shade has taken on more of their colour.
		vec3 bright = sun * clear * 1.35 * clamp((dot(n, light_sun.xyz) + 0.3) / 1.3, 0.0, 1.0);
		bright += lamps * clamp(dot(n, lamp) * 0.8 + 0.35, 0.0, 1.0);
		float grey = max(dot(paint, vec3(0.2126, 0.7152, 0.0722)), 0.0001);
		vec3 c = paint * pow(paint / grey, vec3(0.25 * (1.0 - clear))) * (bright + around * more * 1.2) * mix(0.2, 1.23, lies.x);

		float rough = lies.y * roughness;
		// Where a lock turns away from the light, the hairs before it take the shine as well.
		float reached = clamp((dot(lock, light_sun.xyz) + 0.3) / 1.3, 0.0, 1.0);
		c += bands(t, way, light_sun.xyz, paint, rough) * sun * clear * reached * lies.x;
		c += bands(t, way, lamp, paint, rough + 0.35) * lamps * 0.5 * lies.x;  // many lamps from many sides make a wide band
		c += rim * pow(1.0 - clamp(dot(lock, way), 0.0, 1.0), 3.0) * (0.6 + 0.4 * lock.y) * lies.x * (paint * 0.7 + 0.3) * (light_sky * more + 0.25 * sun);
		DIFFUSE_LIGHT += dithered(finished(c, place, to_eye, person), FRAGCOORD.xy);
	}
}
