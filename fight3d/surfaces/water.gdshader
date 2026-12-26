// Water. How deep it is gives the colour, the waves bend what lies under it and gather the sun on
// the bottom, foam runs along the shore, and the sky and what stands beyond it mirror in it.
//
// Every corner of its shape says in UV2.x how deep the water is there, in metres, and in UV2.y how
// far it is to a post or a hull, up to 1.5. The colour's alpha is how much of the board is left.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled, depth_draw_always;

#include "res://light/light.gdshaderinc"
#include "res://surfaces/waves.gdshaderinc"

uniform sampler2D screen : hint_screen_texture, repeat_disable, filter_linear;
uniform sampler2D depths : hint_depth_texture, repeat_disable, filter_nearest;
global uniform sampler2D water_foam : filter_linear_mipmap_anisotropic, repeat_enable;  // alpha: the light that waves gather

uniform vec3 absorb = vec3(0.52, 0.075, 0.085);  // how fast it swallows red, green and blue, for each metre
uniform vec3 body : source_color = vec3(0.02, 0.50, 0.56);  // what the water itself gives back
uniform float murk = 0.24;  // how soon the bottom is lost
uniform float swell = 1.0;  // how high the waves are
uniform float foam_much = 1.0;
uniform sampler2D net : filter_linear, repeat_disable;  // the light that these waves gather on the bottom (net.gd)
uniform vec4 net_area = vec4(0.0);  // where it lies, or nothing for one that is only a picture
uniform float side = 0.0;  // of the squares whose lines are drawn on it, if any

varying vec3 place;
varying vec3 to_eye;
varying float deep;
varying float near_by;
varying float board;
varying vec3 facing;
varying vec3 sparkling;  // the same with every ripple, for what glitters
varying vec3 below;  // what is seen through it
varying float gathered;  // how much of the sun's light is on the bottom there, next to 1 under still water
varying float clear;  // how much of that is left
varying vec4 mirrored;
varying float foam;
varying float rough;
varying vec2 line;  // of a square: the dark one, and the pale one beside it
varying vec4 behind;  // what the water meets here, and how much of the pixel that takes

/// They die down towards the shore, and far off, where they would only flicker.
float _strength(vec3 at, vec3 eye) {
	return swell * _rising(deep) * smoothstep(160.0, 40.0, length(eye));
}

/// What the camera sees at a spot of the screen, as a place in the world.
vec3 _seen_at(vec2 uv, mat4 from_screen, mat4 from_view) {
	float z = texture(depths, uv).r;
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	z = z * 2.0 - 1.0;
#endif
	vec4 v = from_screen * vec4(uv * 2.0 - 1.0, z, 1.0);
	return (from_view * vec4(v.xyz / v.w, 1.0)).xyz;
}

/// A colour of the screen as light again.
vec3 _light_at(vec2 uv) {
	vec3 c = texture(screen, uv).rgb;
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	c = to_real(c);
#endif
	return ungraded(c);
}

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	deep = UV2.x;
	near_by = UV2.y;
	board = COLOR.a;
	// The highest crest comes up to the water's height, so it never washes over a square's marks.
	float strength = _strength(place, CAMERA_POSITION_WORLD - place);
	float up = _waves(place.xz, strength).x - 0.1 * strength;
	VERTEX.y += up;
	place.y += up;
	to_eye = CAMERA_POSITION_WORLD - place;
}

void fragment() {
	float dist = length(to_eye);
	vec3 way = to_eye / dist;
	float far = smoothstep(14.0, 120.0, dist);
	float calm = _calm(deep);
	vec3 waves = _waves(place.xz, _strength(place, to_eye));
	vec2 ripples = _ripples(place.xz);
	vec2 broad = _broad(place.xz);
	broad *= mix(1.0, 0.45, far);
	vec2 slope = (ripples * mix(0.55, 0.12, far) + broad) * 0.34 * calm + waves.yz;
	facing = normalize(vec3(-slope.x, 1.0, -slope.y));
	sparkling = normalize(vec3(-(ripples * mix(0.8, 0.2, far) + broad) * 0.34 - waves.yz, 1.0).xzy);
	rough = mix(0.10, 0.24, far);

	// What lies under it, bent by the broader waves; the ripples would only shred the picture. A
	// bent look may not end on something above the water, nor right beside it.
	vec2 lens = (ripples * mix(0.16, 0.05, far) + broad) * 0.34 * calm + waves.yz;
	vec2 bend = (VIEW_MATRIX * vec4(-lens.x, 0.0, -lens.y, 0.0)).xy * vec2(1.0, -1.0);
	bend *= vec2(PROJECTION_MATRIX[0][0], abs(PROJECTION_MATRIX[1][1])) * 0.5 / dist * min(deep, 1.6) * 0.45 * clamp(way.y * 2.2, 0.10, 1.0);
	vec3 straight = _seen_at(SCREEN_UV, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
	bend *= clamp((place.y - straight.y) * 3.0, 0.0, 1.0);
	vec2 uv = SCREEN_UV;
	vec3 bottom = straight;
	vec2 px = 1.5 / VIEWPORT_SIZE;
	for (int i = 0; i < 3; i++) {
		vec2 look = clamp(SCREEN_UV + bend * (i == 0 ? 1.0 : i == 1 ? 0.5 : -0.5), 0.001, 0.999);
		vec3 there = _seen_at(look, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		float top = there.y;
		for (int beside = 0; beside < 4; beside++) {
			vec2 off = vec2(beside < 2 ? px.x : 0.0, beside < 2 ? 0.0 : px.y) * (beside % 2 == 0 ? 1.0 : -1.0);
			top = max(top, _seen_at(look + off, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX).y);
		}
		if (top < place.y + 0.02) {
			uv = look;
			bottom = there;
			break;
		}
	}
	float down = clamp(place.y - bottom.y, 0.0, 14.0);
	float slant = sqrt(1.0 - (1.0 - way.y * way.y) / 1.77);
	below = _light_at(uv);
	// The waves gather the sun into a net of light on the bottom. In deep water it is less sharp.
	if (net_area.z > 0.0) {
		vec2 at = (bottom.xz - net_area.xy) / net_area.zw;
		vec2 inside = min(at, 1.0 - at) * 20.0;
		// Far off one pixel sees a long strip of the bottom, so it takes more than one look there.
		vec2 strip = way.xz * dist * 2.0 / (abs(PROJECTION_MATRIX[1][1]) * VIEWPORT_SIZE.y * max(way.y, 0.1) * net_area.zw);
		gathered = 0.0;
		for (int i = 0; i < 4; i++) {
			float one = texture(net, at + strip * (float(i) * 0.25 - 0.375)).r;
			gathered += one * one * 2.0;
		}
		gathered = mix(1.0, gathered, clamp(min(inside.x, inside.y), 0.0, 1.0) * smoothstep(0.0, 0.1, down) * exp(-0.12 * down));
	} else {
		vec2 at = (bottom.xz - light_sun.xz * down * 0.3) / 2.6;  // drawn out by more, it would streak where the bottom slopes
		gathered = min(texture(water_foam, at + NOW * 0.02).a, texture(water_foam, at * 0.83 + vec2(0.37, 0.61) - NOW * 0.017).a);
		gathered = 1.0 + (gathered * gathered * 13.0 - 2.5) * smoothstep(0.02, 0.35, down) * exp(-down * 0.35) * 0.55;
	}
	below = mix(below, air(-way) * kept_light(place), smoothstep(6.0, 13.0, down));  // far down nothing can be told apart
	clear = exp(-murk * down / slant);
	below *= exp(-absorb * (down / slant + down * 0.75)) * mix(0.85, 1.0, clear);

	// Foam: at the edge, in a line that runs in, round posts and hulls, and a little on the crests.
	vec3 wide = texture(water_foam, place.xz / 3.1 + broad * 0.05 + vec2(0.004, -0.010) * NOW).rgb;
	vec3 fine = texture(water_foam, place.zx / 1.3 + ripples * 0.04 + vec2(0.01, 0.0) * NOW).rgb;
	float ragged = (wide.b - 0.5) * 0.10 + (fine.g - 0.5) * 0.04;
	float edge = deep + ragged * smoothstep(0.0, 0.12, deep);
	float much = 0.92 * smoothstep(0.085, 0.0, edge) + 0.42 * smoothstep(0.55, 0.05, edge);
	much += 0.62 * smoothstep(0.16, 0.05, abs(edge - 0.17 - 0.05 * sin(place.x * 0.7 + NOW * 0.6))) * smoothstep(0.25, 0.6, wide.b);
	much = max(much, max(0.95 * smoothstep(0.22, 0.0, near_by + ragged * 0.6), 0.40 * smoothstep(0.75, 0.1, near_by)));
	float crest = texture(water_foam, place.xz / 41.0 + vec2(0.006, 0.009) * NOW).b + waves.x * 2.0;
	much = max(much, 0.22 * smoothstep(0.62, 0.9, crest) * smoothstep(1.4, 2.6, deep)) * foam_much;
	foam = smoothstep(1.0 - much, 1.34 - much, wide.r * 0.72 + fine.r * 0.28) * smoothstep(0.0, 0.10, much);
	foam *= (0.62 + 0.38 * smoothstep(0.35, 0.95, fine.r)) * smoothstep(-0.004, 0.008, place.y - bottom.y);

	// What stands beyond it: the way on from the mirror is followed over the screen.
	mirrored = vec4(0.0);
	vec3 out_ = reflect(-way, normalize(vec3(-slope.x * 0.4, 1.0, -slope.y * 0.4)));
	out_.y = max(out_.y, 0.02);
	float shine = 0.02 + 0.98 * pow(1.0 - max(dot(facing, way), 0.02), 5.0);
	if (shine > 0.03 && dist < 120.0) {
		float stride = 0.12 + dist * 0.012;
		vec3 at = place + out_ * stride * fract(52.9829189 * fract(dot(FRAGCOORD.xy, vec2(0.06711056, 0.00583715))));
		for (int i = 0; i < 28; i++) {
			at += out_ * stride;
			vec4 on = PROJECTION_MATRIX * (VIEW_MATRIX * vec4(at, 1.0));
			vec2 spot = on.xy / on.w * 0.5 + 0.5;
			if (on.w <= 0.0 || spot != clamp(spot, 0.0, 1.0)) {
				break;
			}
			vec3 met = _seen_at(spot, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
			float past = length(at - CAMERA_POSITION_WORLD) - length(met - CAMERA_POSITION_WORLD);
			if (past > 0.0 && past < stride * 2.5 + 0.2 && met.y > place.y) {
				vec2 inside = min(spot, 1.0 - spot) * 12.0;
				mirrored = vec4(_light_at(spot), clamp(min(inside.x, inside.y), 0.0, 1.0));
				break;
			}
			stride *= 1.17;
		}
	}

	vec2 into = abs(fract(place.xz / max(side, 0.01)) - 0.5);
	float rim = 0.5 - max(into.x, into.y);
	vec2 wide_ = vec2(0.010, 0.024);
	line = 1.0 - smoothstep(wide_, wide_ + max(fwidth(rim), 0.004) * 1.5, vec2(rim));
	line.y -= line.x;

	behind = vec4(0.0);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	// The browser draws the water without smooth edges, so where it meets a hull or a post the
	// last pixel is shared by hand.
	float gap = length(straight - CAMERA_POSITION_WORLD) - dist;
	if (gap < 0.4) {
		float taken = 1.0 - clamp(gap / clamp(fwidth(gap) * 1.8, 0.0001, dist * 0.005), 0.0, 1.0);
		behind = vec4(_light_at(SCREEN_UV), taken);
	}
#endif
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		float dist = length(to_eye);
		vec3 way = to_eye / dist;
		vec3 n = normalize(facing);
		float kept = kept_light(place);
		vec3 sun = LIGHT_COLOR / PI * kept;
		vec3 sky = light_sky * kept;
		float seen = mix(1.0, ATTENUATION, 0.62) * through_clouds(place);
		vec3 lamps = lamp_light(place);
		// The sky lights the bottom evenly, so there is no net in a shadow, and only a faint one at dusk.
		vec3 direct = sun * light_sun.y * ATTENUATION * through_clouds(place);
		vec3 c = below * (1.0 + (gathered - 1.0) * direct / (direct + sky)) + from_paint(body) * (sun * light_sun.y * mix(0.45, 1.0, seen) + sky * 0.9 + lamps * 0.10) * (1.0 - clear);

		vec3 back = reflect(-way, n);
		vec3 there = mix(air(vec3(back.x, abs(back.y), back.z)) * kept, mirrored.rgb, mirrored.a);
		c = mix(c, there, min(0.02 + 0.98 * pow(1.0 - max(dot(n, way), 0.02), 5.0), 0.85));

		// The sun and the lamps glitter on the waves.
		c += _glint(vec3(0.02), rough + 0.08, normalize(sparkling), way, light_sun.xyz) * 0.35 * sun * seen;
		for (int i = 0; i < light_lamps_count; i++) {
			vec4 lamp = texelFetch(light_lamps_at, ivec2(i, 0), 0);
			vec3 to = lamp.xyz - place;
			float d = dot(to, to);
			float nh = max(dot(normalize(sparkling), normalize(way + to / sqrt(d))), 0.0);
			float q = nh * nh * (0.0009 - 1.0) + 1.0;
			c += texelFetch(light_lamps_at, ivec2(i, 1), 0).rgb * lamp.w / (d + 0.3) * min(0.0009 / (q * q) * 0.25, 30.0) * 0.20 * light_lamps;
		}

		vec3 white = vec3(0.90, 0.93, 0.92) * (sun * seen * (light_sun.y * 0.9 + 0.1) + sky * 0.62 + light_ground * kept * 0.22 + lamps * 0.35);
		c = mix(c, white, foam * 0.94);
		if (side > 0.0) {
			vec2 drawn = line * step(0.999, board);
			c = mix(c * (1.0 - 0.45 * drawn.x), white, 0.16 * drawn.y);
		}
		c = mix(calmed(c, place), behind.rgb, behind.a);
		c = graded(mix(air(-way), c, exp(-light_haze.a * dist)));
		DIFFUSE_LIGHT += dithered(mix(graded(air(-way)), c, board), FRAGCOORD.xy);
	}
}
