// Sand, and the sea that runs up it. `inland` is how far a place is from the water's edge, in
// metres, and less than 0 under water. Include it after light.gdshaderinc.

global uniform sampler2D water_foam : filter_linear_mipmap_anisotropic, repeat_enable;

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

/// Foam as a sheet with round holes in it that grow until only threads are left (after Howard
/// Pyle's "The Mermaid"): how much of it there is, `torn` from 0 to 1.
float _lace(vec2 p, float torn) {
	vec2 at = floor(p);
	float hole = 9.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 cell = at + vec2(float(x), float(y));
			vec2 middle = cell + 0.5 + 0.8 * (vec2(_speck(cell), _speck(cell + 17.3)) - 0.5);
			hole = min(hole, length(p - middle) - torn * (0.35 + 0.65 * _speck(cell + 5.1)));
		}
	}
	return smoothstep(0.0, 0.06 + fwidth(p.x), hole);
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
	float wet;
};

/// What a beach looks like here. `sandy` says how much of the ground is sand, `tide` whether waves run up it.
Beach beach(vec3 paint, vec2 p, float inland, float sandy, float tide) {
	Beach b = Beach(paint, vec2(0.0), 0.95, 0.0);
	float shown = max(fwidth(p.x), fwidth(p.y));  // metres to a pixel
	float patches = _cloud(p * 0.45 + 5.0) * 0.65 + _cloud(p * 1.9) * 0.35;
	b.paint *= mix(vec3(1.0), mix(vec3(0.84, 0.80, 0.74), vec3(1.10, 1.08, 1.04), patches), sandy);
	// The wind draws ripples, here and there.
	float wander = dot(p, vec2(0.83, 0.56)) * 42.0 + 5.0 * _cloud(p * 0.9) + 2.0 * _cloud(p * 2.3);
	float ripple = sandy * smoothstep(0.42, 0.75, _cloud(p * 0.33 + 9.0)) * smoothstep(0.8, 1.6, inland) * (1.0 - smoothstep(0.02, 0.05, shown));
	b.lean = vec2(0.83, 0.56) * cos(wander) * 0.20 * ripple;
	b.paint *= 1.0 + 0.05 * ripple * sin(wander) + sandy * 0.10 * (_speck(floor(p * 70.0)) - 0.5) * (1.0 - smoothstep(0.006, 0.02, shown));

	if (inland > 6.0) {
		return b;
	}
	// Dry weed and bits of wood lie where the highest waves left them.
	float line = inland - REACH - 0.18 - 0.35 * (_cloud(p * 0.7 + 40.0) - 0.5);
	vec2 bent = p * 7.0 + 2.5 * vec2(_cloud(p * 5.0), _cloud(p * 5.0 + 11.0));
	float threads = min(abs(_cloud(bent) - 0.5), abs(_cloud(bent * 1.7 + 4.0) - 0.45));
	float weed = 1.0 - smoothstep(0.035, 0.035 + max(0.03, shown * 6.0), threads);
	weed *= smoothstep(0.50, 0.60, _cloud(p * 2.3 + 20.0)) * smoothstep(0.17, 0.04, abs(line)) * tide * sandy;
	b.paint = mix(b.paint, vec3(0.050, 0.028, 0.016), 0.85 * weed);
	vec4 shell = _shells(p, inland) * sandy;
	b.paint = shell.a > 0.0 ? mix(b.paint, shell.rgb, shell.a) : b.paint * (1.0 + 0.45 * shell.a);

	vec3 wave = _wave_up(p);
	float film = tide * smoothstep(0.0, 0.03, wave.x - inland);
	float damp = max(1.0 - smoothstep(-0.05, 0.16, inland + (_cloud(p * 1.7) - 0.5) * 0.2), tide * (1.0 - smoothstep(-0.12, 0.10, inland - wave.y)));
	b.wet = damp;
	b.paint *= mix(vec3(1.0), vec3(0.50, 0.44, 0.38), damp);
	b.rough = mix(b.rough, mix(0.30, 0.16, film), damp * mix(0.5, 1.0, sandy));
	b.lean *= 1.0 - damp;
	b.paint = mix(b.paint, b.paint * vec3(0.72, 0.95, 0.92) + vec3(0.0, 0.012, 0.014), film);
	if (film <= 0.0) {
		return b;
	}
	// The foam is thickest at the wave's end. Behind it, and as it drains, it tears.
	float behind = wave.x - inland;
	float torn = clamp(0.12 + behind * 1.1 + wave.z * 0.55, 0.0, 1.0);
	float foam = film * _lace(p * 4.6 + 0.6 * vec2(_cloud(p * 3.0), _cloud(p * 3.0 + 7.0)), torn) * (1.0 - smoothstep(0.5, 1.0, wave.z) * 0.8);
	foam = max(foam, film * smoothstep(0.045, 0.02, behind) * (1.0 - 0.6 * wave.z));
	foam *= 0.75 + 0.25 * texture(water_foam, p / 1.3).r;
	b.paint = mix(b.paint, vec3(0.86, 0.90, 0.89), foam * 0.94);
	b.rough = mix(b.rough, 0.9, foam);
	return b;
}
