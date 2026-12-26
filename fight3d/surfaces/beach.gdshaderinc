// Sand, and the sea that runs up it. `inland` is how far a place is from the water's edge, in
// metres, and less than 0 under water. Include it after light.gdshaderinc.

global uniform sampler2D water_foam : filter_linear_mipmap_anisotropic, repeat_enable;
global uniform sampler2D sand_relief : filter_linear_mipmap_anisotropic, repeat_enable;  // how loose sand leans in red and green, and rippled sand in blue and alpha

const float BEAT = 7.0;  // seconds from one wave to the next
const float REACH = 0.95;  // how far the longest tongue of a wave runs up, in metres

/// The far end of the wave that is running up here: how far inland it is now, how far it gets at
/// most, and how far it has drained away since then, 0 to 1.
vec3 _wave_up(vec2 p) {
	float most = REACH * (0.25 + 0.75 * _cloud(p * 0.55 + 3.0)) + 0.10 * _cloud(p * 2.7);
	float now = fract(NOW / BEAT + _cloud(p * 0.13) * 2.0);
	float up = now < 0.3 ? smoothstep(-0.08, 0.3, now) : 1.0 - smoothstep(0.3, 1.0, now);
	return vec3(mix(-0.15, most, up), most, clamp((now - 0.3) / 0.7, 0.0, 1.0));
}

/// Foam that tears until only threads are left: how much of it there is, `torn` from 0 to 1.
float _lace(vec2 p, float torn) {
	float net = max(texture(water_foam, p / 1.7).r, 0.85 * texture(water_foam, p.yx / 0.9 + 0.3).r);
	return smoothstep(torn - 0.12, torn + 0.22, net);
}

/// Dry sea grass, washed together: how much of the ground its blades cover here.
float _weed(vec2 p) {
	float much = 0.0;
	for (int layer = 0; layer < 3; layer++) {
		vec2 at = p * 17.0 + float(layer) * vec2(5.3, 9.1);
		for (int y = -1; y <= 1; y++) {
			for (int x = -1; x <= 1; x++) {
				vec2 cell = floor(at) + vec2(float(x), float(y));
				float turn = _speck(cell + 2.7) * PI;
				vec2 way = vec2(cos(turn), sin(turn));
				vec2 to = at - cell - vec2(_speck(cell), _speck(cell + 17.3));
				float along = dot(to, way);
				float aside = dot(to, vec2(-way.y, way.x)) + (_speck(cell + 7.9) - 0.5) * 0.9 * along * along;
				much = max(much, smoothstep(0.075, 0.035, abs(aside)) * smoothstep(0.95, 0.8, abs(along)));
			}
		}
	}
	return much;
}

/// A shell or a pebble here and there: its colour, and how much of it lies here. Below 0 is its shade.
vec4 _shells(vec2 p, float inland) {
	vec2 cell = floor(p / 0.34);
	float chance = _speck(cell + 31.7);
	float band = smoothstep(0.5, 0.9, inland) * smoothstep(1.9, 1.2, inland);
	if (chance > 0.05 + 0.30 * band) {
		return vec4(0.0);
	}
	float turn = chance * 400.0;
	vec2 to = p - (cell + 0.25 + 0.5 * vec2(_speck(cell + 3.1), _speck(cell + 8.7))) * 0.34;
	vec2 size = vec2(0.030, 0.021) * (0.55 + 0.75 * _speck(cell + 1.9));
	mat2 round_ = mat2(vec2(cos(turn), sin(turn)), vec2(-sin(turn), cos(turn)));
	vec2 on = (to * round_) / size;
	vec2 beside = ((to + light_sun.xz * 0.016) * round_) / size;
	float soft = fwidth(on.x) + 0.05;
	float here = 1.0 - smoothstep(1.0 - soft, 1.0, length(on));
	float kind = _speck(cell + 12.3);
	vec3 c = kind < 0.45 ? vec3(0.80, 0.72, 0.60) : kind < 0.7 ? vec3(0.72, 0.47, 0.36) : vec3(0.30, 0.27, 0.24);
	c *= 0.80 + 0.35 * on.y * 0.5 + (kind < 0.7 ? 0.10 * sin(atan(on.x, on.y + 1.4) * 22.0) : 0.0);
	return vec4(c, here > 0.0 ? here : -(1.0 - smoothstep(0.6, 1.2, length(beside))));
}

/// How the sand leans here, along x and z. `ripples` says how much of it the wind has rippled.
vec2 _relief(vec2 p, float ripples) {
	vec2 loose = mix(texture(sand_relief, p / 2.0).rg, texture(sand_relief, p.yx / 2.9 + 0.37).gr, smoothstep(0.35, 0.65, _cloud(p * 0.5 + 21.0)));
	mat2 turned = mat2(vec2(0.83, 0.56), vec2(-0.56, 0.83));  // so that no ripple runs along the squares
	vec2 rippled = turned * (texture(sand_relief, p * turned / 3.0).ba - 0.5);
	return mix((loose - 0.5) * 1.11, rippled * 1.22, ripples);
}

/// How much of the line between two squares lies here.
float square_line(vec2 p, float side) {
	vec2 into = abs(fract(p / side) - 0.5);
	float rim = 0.5 - max(into.x, into.y);
	return 1.0 - smoothstep(0.008, 0.008 + max(fwidth(rim), 0.004) * 1.5, rim);
}

struct Beach {
	vec3 paint;
	vec2 lean;  // of the surface, along x and z
	float rough;
};

/// What a beach looks like here. `sandy` says how much of the ground is sand, `tide` whether waves run up it.
Beach beach(vec3 paint, vec2 p, float inland, float sandy, float tide) {
	Beach b = Beach(paint, vec2(0.0), 0.95);
	float shown = max(fwidth(p.x), fwidth(p.y));  // metres to a pixel
	float patches = _cloud(p * 0.45 + 5.0) * 0.65 + _cloud(p * 1.9) * 0.35;
	b.paint *= mix(vec3(1.0), mix(vec3(0.84, 0.80, 0.74), vec3(1.10, 1.08, 1.04), patches), sandy);
	if (sandy > 0.0) {
		b.lean = _relief(p, smoothstep(0.42, 0.75, _cloud(p * 0.33 + 9.0)) * smoothstep(0.8, 1.6, inland)) * sandy * mix(1.0, 0.55, smoothstep(0.004, 0.02, shown));
		b.paint *= 1.0 + sandy * 0.10 * (_speck(floor(p * 70.0)) - 0.5) * (1.0 - smoothstep(0.006, 0.02, shown));
	}

	if (inland > 6.0) {
		return b;
	}
	// Dry sea grass lies where the highest waves left it.
	float line = abs(inland - REACH - 0.22 - 0.35 * (_cloud(p * 0.7 + 40.0) - 0.5)) / 0.15;
	float heap = 0.55 * _cloud(p * 4.0 + 20.0) + 0.45 * _cloud(p * 15.0) + 0.45 * _cloud(p * 0.8 + 60.0) - 0.45 * line;
	heap = smoothstep(0.50, 0.75, heap) * smoothstep(1.4, 1.0, line) * tide * sandy;
	if (heap > 0.0) {
		float far = smoothstep(0.006, 0.015, shown);
		vec3 dry = mix(vec3(0.110, 0.066, 0.034), vec3(0.38, 0.26, 0.145), mix(_speck(floor(p * 31.0)), 0.5, far));
		b.paint = mix(b.paint, vec3(0.055, 0.033, 0.018), 0.7 * smoothstep(0.35, 0.9, heap));
		b.paint = mix(b.paint, dry, mix(_weed(p), 0.6, far) * smoothstep(0.0, 0.2, heap));
	}
	vec4 shell = _shells(p, inland) * sandy;
	b.paint = shell.a > 0.0 ? mix(b.paint, shell.rgb, shell.a) : b.paint * (1.0 + 0.45 * shell.a);

	vec3 wave = _wave_up(p);
	float film = tide * smoothstep(0.7, 0.9, sandy) * smoothstep(0.0, 0.03, wave.x - inland);
	float damp = max(1.0 - smoothstep(-0.05, 0.16, inland + (_cloud(p * 1.7) - 0.5) * 0.2), tide * (1.0 - smoothstep(-0.12, 0.10, inland - wave.y)));
	b.paint *= mix(vec3(1.0), mix(vec3(0.72, 0.66, 0.60), vec3(0.88), smoothstep(0.0, -0.6, inland)), damp);  // under water it looks pale again
	b.rough = mix(b.rough, mix(0.30, 0.16, film), damp * mix(0.5, 1.0, sandy));
	b.lean *= 1.0 - damp;
	b.paint = mix(b.paint, b.paint * vec3(0.80, 0.95, 0.92) + vec3(0.0, 0.010, 0.012), film);
	if (film <= 0.0) {
		return b;
	}
	// The wave itself is clear. Only its end carries foam, which tears as the water drains.
	float behind = wave.x - inland;
	float thick = 0.03 + 0.10 * _cloud(p * 2.1 + 30.0);
	float foam = smoothstep(thick, 0.3 * thick, behind) * (1.0 - 0.7 * wave.z);
	foam = max(foam, _lace(p + 0.12 * vec2(_cloud(p * 3.0), _cloud(p * 3.0 + 7.0)), clamp(0.35 + behind * 1.1 + wave.z * 0.6, 0.0, 1.0)));
	foam *= film;
	b.paint = mix(b.paint, vec3(0.86, 0.88, 0.85), foam * 0.85);
	b.rough = mix(b.rough, 0.9, foam);
	return b;
}
