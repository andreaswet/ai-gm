// How everything in the view is lit, the same in the browser and on a desktop.
//
// The browser's renderer (Compatibility) turns each light into screen colours by itself and only
// then adds them up, so a grey that should come out as 0.50 beside a sun with shadows came out as
// 0.72. Here the sun's own pass brings the light from the sky and the ground along, and the haze
// and the last grading too, so there is one sum and it is done on real light in both renderers.
//
// A shader that uses this has `ambient_light_disabled, specular_disabled` as render modes, writes
// ALBEDO = vec3(1.0), and calls `lit` from light(). All colours here are real light, not screen
// colours: `from_paint` and `from_corner` turn them. The numbers come from light.gd.

global uniform vec3 light_sky;  // from straight above, on what the sun doesn't reach
global uniform vec3 light_ground;  // thrown back up by the ground
global uniform vec4 light_haze;  // the air's colour far off, and how thick it is for each metre
global uniform vec4 light_glow;  // what is added to the air towards the sun, and to the edge of a shadow
global uniform vec3 light_below;  // around the board, seen from above
global uniform vec4 light_sun;  // the way to the sun or the moon, and how much clouds take of it
global uniform vec4 light_grade;  // exposure, contrast, richness of colour, richness in the shade
global uniform sampler2D light_lamps_at : filter_nearest, repeat_disable;  // a column for each lamp: its place and strength, and its colour
global uniform int light_lamps_count;
global uniform float light_lamps;  // how bright they are at this hour
global uniform float light_moves;  // 0 for a player who asked for less motion, otherwise 1
global uniform vec2 light_known;  // of the light worked out beforehand: 0 the day's, 1 the night's; and how much of it
global uniform vec4 light_calm;  // how far strong colours step back near the fight, and away from it; the light left there; people's richness
global uniform vec4 light_fight;  // where it is, along x and z, and how wide; and how much more light people get

#define NOW (TIME * light_moves)

vec3 to_real(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}

vec3 to_screen(vec3 c) {
	return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

/// A colour from a texture or a uniform that is marked source_color.
vec3 from_paint(vec3 c) {
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	return to_real(c);
#else
	return c;
#endif
}

/// A colour in the corners of a mesh. No renderer turns these.
vec3 from_corner(vec3 c) {
	return to_real(c);
}

float _speck(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float _cloud(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
			mix(_speck(i), _speck(i + vec2(1.0, 0.0)), f.x),
			mix(_speck(i + vec2(0.0, 1.0)), _speck(i + vec2(1.0, 1.0)), f.x),
			f.y);
}

/// How much of the sun the clouds let through at a place in the world.
float through_clouds(vec3 place) {
	vec2 p = (place.xz - light_sun.xz * place.y / max(light_sun.y, 0.2)) / 17.0 + NOW * 0.012;
	float thick = _cloud(p) * 0.65 + _cloud(p * 2.3 + 7.0) * 0.35;
	return 1.0 - light_sun.w * smoothstep(0.42, 0.68, thick);
}

/// The air in a direction: the sky above, haze at the horizon, a quiet dark around the board.
vec3 air(vec3 way) {
	float up = way.y;
	float near_sun = pow(max(dot(way, light_sun.xyz), 0.0), 6.0);
	vec3 haze = light_haze.rgb + light_glow.rgb * near_sun;
	vec3 sky = mix(haze, light_sky, 1.0 - exp(-max(up, 0.0) * 4.0));
	return mix(sky, light_below, smoothstep(0.0, 0.55, -up));
}

/// The last step: exposure, a little contrast, colour kept rich, and highlights that roll off
/// without turning grey or changing hue (after Khronos' PBR Neutral curve).
vec3 graded(vec3 c) {
	c *= light_grade.x;
	c = 0.18 * pow(max(c, vec3(0.0)) / 0.18, vec3(light_grade.y));
	c = max(mix(vec3(dot(c, vec3(0.2126, 0.7152, 0.0722))), c, light_grade.z), vec3(0.0));
	float peak = max(c.r, max(c.g, c.b));
	const float START = 0.72;
	if (peak > START) {
		float d = 1.0 - START;
		float kept = 1.0 - d * d / (peak + d - START);
		c *= kept / peak;
		c = mix(vec3(kept), c, 1.0 / (0.15 * (peak - kept) + 1.0));
	}
	return c;
}

/// Back from the graded colour to light, nearly, for what is seen through water.
vec3 ungraded(vec3 c) {
	return 0.18 * pow(max(c, vec3(0.0)) / 0.18, vec3(1.0 / light_grade.y)) / light_grade.x;
}

/// How far from the fight a place is: 0 there, 1 well away.
float away_from_fight(vec3 place) {
	return smoothstep(light_fight.z, light_fight.z * 2.0, distance(place.xz, light_fight.xy));
}

/// How much of the sun's and the sky's light a place keeps. Away from the fight that is less, but
/// lamps keep all of theirs (D-377).
float kept_light(vec3 place) {
	return mix(1.0, light_calm.z, away_from_fight(place));
}

/// The place steps back behind the people who fight in it: its strong colours become quieter.
vec3 calmed(vec3 c, vec3 place) {
	float most = max(c.r, max(c.g, c.b));
	float strong = smoothstep(0.45, 0.95, 1.0 - min(c.r, min(c.g, c.b)) / max(most, 0.0001));
	return mix(c, vec3(dot(c, vec3(0.2126, 0.7152, 0.0722))), mix(light_calm.x, light_calm.y, away_from_fight(place)) * strong);
}

/// The last steps for the light on a surface: how strong its colours are, the haze and the grading.
/// `person` is 1 for whoever fights here and 0 for the place.
vec3 finished(vec3 c, vec3 place, vec3 to_eye, float person) {
	// Richer clothes help to find people from the fight camera. Close by they keep their own colours.
	float far = length(to_eye);
	float richer = mix(1.0, light_calm.w, smoothstep(8.0, 16.0, far));
	vec3 rich = max(mix(vec3(dot(c, vec3(0.2126, 0.7152, 0.0722))), c, richer), vec3(0.0));
	c = mix(calmed(c, place), rich, person);
	return graded(mix(air(-to_eye / far), c, exp(-light_haze.a * far)));
}

/// Hides the steps between one screen colour and the next in skies and haze.
vec3 dithered(vec3 c, vec2 pixel) {
	float grain = fract(52.9829189 * fract(dot(pixel, vec2(0.06711056, 0.00583715)))) - 0.5;
	return max(c + grain * (0.0006 + 0.0075 * sqrt(max(c, vec3(0.0)))), vec3(0.0));
}

/// Lamplight on what moves: it falls off with the distance, but nothing stands in its way.
vec3 lamp_light(vec3 place) {
	vec3 all = vec3(0.0);
	for (int i = 0; i < light_lamps_count; i++) {
		vec4 lamp = texelFetch(light_lamps_at, ivec2(i, 0), 0);
		vec3 to = lamp.xyz - place;
		all += texelFetch(light_lamps_at, ivec2(i, 1), 0).rgb * lamp.w / (dot(to, to) + 0.1);
	}
	return all * light_lamps;
}

/// The way that most of the lamps' light comes from, for the shape and the shine it gives.
vec3 lamp_way(vec3 place) {
	vec3 way = vec3(0.0, 0.001, 0.0);
	for (int i = 0; i < light_lamps_count; i++) {
		vec4 lamp = texelFetch(light_lamps_at, ivec2(i, 0), 0);
		vec3 to = lamp.xyz - place;
		float d = dot(to, to);
		way += to / sqrt(d) * lamp.w / (d * d + 0.02);
	}
	return normalize(way);
}

/// The shine of a light in a rough surface.
vec3 _glint(vec3 mirror, float rough, vec3 normal, vec3 way, vec3 to_light) {
	float a = rough * rough;
	vec3 between = normalize(way + to_light);
	float nh = clamp(dot(normal, between), 0.0, 1.0);
	float d = nh * nh * (a * a - 1.0) + 1.0;
	return (mirror + (1.0 - mirror) * pow(1.0 - clamp(dot(way, between), 0.0, 1.0), 5.0)) * a * a / (d * d);
}

struct Surface {
	vec3 paint;  // its colour, as real light
	vec3 normal;  // in the world
	vec3 place;  // in the world
	float open;  // how much of the sky it sees, 0 to 1
	float rough;
	float metal;
	float rim;  // light along the outline, 0 to 1; whatever has some is a person
	float skin;  // 1 lets light in and gives it back red
	float stroke;  // -0.5 to 0.5, breaks up the edge of the shade along the brush strokes
	vec3 through;  // the light that a leaf or a sail lets through from behind
};

/// Light that was worked out beforehand, or that only some surfaces get.
struct Extra {
	vec4 around;  // from the sky and from everything around; a is how much of it counts
	vec3 lamps;  // from the lamps
	vec3 lamp_way;  // where most of that comes from
	float lets_in;  // how much sun reaches the back of a thin sheet although the sheet stands in its way
};

/// All the light on a surface, graded. `to_eye` is the way to the camera, `sun` LIGHT_COLOR / PI and
/// `seen` ATTENUATION.
/// The shares for skin, strokes and hollows come from the painted characters (D-320).
vec3 lit(Surface s, Extra e, vec3 to_eye, vec3 sun, float seen) {
	float person = step(0.001, s.rim);
	float more = mix(kept_light(s.place), light_fight.w, person);
	sun *= more;
	float far = length(to_eye);
	vec3 way = to_eye / far;
	vec3 to_sun = light_sun.xyz;
	float facing = dot(s.normal, to_sun);
	float flat_on = 1.0 - clamp(dot(s.normal, way), 0.0, 1.0);
	vec3 clear = vec3(seen * through_clouds(s.place));
	clear = pow(clear, mix(vec3(1.0), vec3(0.65, 1.0, 1.1), s.skin));

	// The sun. It reaches a little round a form, further where light goes into skin.
	vec3 reach = mix(vec3(0.06), vec3(0.42, 0.18, 0.12), s.skin);
	vec3 direct = clamp((facing + s.stroke * (1.0 - 0.5 * abs(facing)) + reach) / (1.0 + reach), 0.0, 1.0);
	direct = mix(direct, smoothstep(vec3(0.05), vec3(0.85), direct), 0.35);
	direct *= clamp(facing + 2.0 * s.open * s.open, 0.0, 1.0);
	vec3 bright = sun * direct * clear;
	bright += sun * s.through * max(-facing, 0.0) * mix(clear, vec3(through_clouds(s.place) * s.open), e.lets_in);
	bright += e.lamps * (clamp(dot(s.normal, e.lamp_way) * 0.8 + 0.35, 0.0, 1.0) + s.through);
	// Where light turns into shadow it is warmest.
	bright += sun * light_glow.rgb * light_glow.a * 4.0 * clear * (1.0 - clear) * max(facing, 0.0);

	// The shade: blue from above, warm from below, and a little of the bright side of the sky.
	// A hollow is darker, and the light that is left in it takes on the paint's colour.
	float up = s.normal.y * 0.5 + 0.5;
	vec3 around = mix(light_ground, light_sky, up * up * (3.0 - 2.0 * up));
	around += light_glow.rgb * 0.16 * (dot(s.normal, normalize(vec3(to_sun.x, 0.15, to_sun.z))) * 0.5 + 0.5);
	float o = s.open;
	around *= max(vec3(o), ((s.paint * 2.0404 - 0.3324) * o + (-4.7951 * s.paint + 0.6417)) * o * o + (2.7552 * s.paint + 0.6903) * o);
	around = mix(around, e.around.rgb * mix(1.0, o, 0.55), e.around.a) * more;
	// Paint looks richer, not greyer, where the sun doesn't reach.
	float grey = dot(s.paint, vec3(0.2126, 0.7152, 0.0722));
	vec3 paint = max(mix(vec3(grey), s.paint, 1.0 + (light_grade.w - 1.0) * (1.0 - clear.g * direct.g)), vec3(0.0));
	vec3 c = paint * (1.0 - s.metal) * (bright + around);

	// The shine of the sun and the lamps, and the sky as the surface mirrors it.
	float rough = clamp(s.rough, 0.06, 1.0);
	vec3 mirror = mix(vec3(0.04), s.paint, s.metal);
	float nv = max(1.0 - flat_on, 0.001);
	float nl = max(facing, 0.0);
	float k = (rough + 1.0) * (rough + 1.0) / 8.0;
	float g = 1.0 / (4.0 * (nv * (1.0 - k) + k) * (nl * (1.0 - k) + k));
	c += _glint(mirror, rough, s.normal, way, to_sun) * g * nl * sun * clear;
	c += _glint(mirror, rough, s.normal, way, e.lamp_way) * 0.25 * max(dot(s.normal, e.lamp_way), 0.0) * e.lamps;
	vec3 back = reflect(-way, s.normal);
	vec3 seen_there = mix(mix(light_ground * 0.7, air(vec3(back.x, max(back.y, 0.0), back.z)), smoothstep(-0.1 - rough, 0.1 + rough, back.y)) * more, around, rough * 0.6);
	c += seen_there * o * (mirror + (max(vec3(1.0 - rough), mirror) - mirror) * pow(flat_on, 5.0));

	// Along the outline, so that someone stands out from the ground behind them.
	c += s.rim * pow(flat_on, 3.0) * (0.6 + 0.4 * s.normal.y) * o * (s.paint * 0.7 + 0.3) * (light_sky * more + 0.25 * sun);

	return finished(c, s.place, to_eye, person);
}
