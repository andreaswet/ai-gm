// The waves on the water. The water itself is drawn with them, and the light net under it is worked
// out from the same ones. Include it after light.gdshaderinc.

global uniform sampler2D water_waves : filter_linear_mipmap_anisotropic, repeat_enable;  // slopes: ripples in red and green, waves in blue and alpha

const vec3 WAVES[5] = vec3[5](vec3(0.35, 0.94, 9.0), vec3(-0.25, 0.97, 5.3), vec3(0.72, 0.69, 3.4), vec3(-0.6, 0.8, 2.3), vec3(0.1, 0.99, 14.0));  // which way, and how long
const float HEIGHTS[5] = float[5](0.028, 0.018, 0.011, 0.008, 0.035);  // 0.1 in all

/// The waves at a place: their height, and how they slope along x and z.
vec3 _waves(vec2 p, float strength) {
	vec3 all = vec3(0.0);
	for (int i = 0; i < 5; i++) {
		float k = TAU / WAVES[i].z;
		float at = k * dot(WAVES[i].xy, p) + sqrt(9.8 * k) * NOW + float(i) * 1.9;
		all += HEIGHTS[i] * vec3(sin(at), k * WAVES[i].xy * cos(at));
	}
	return all * strength;
}

/// How much of these waves is there, by how deep it is: they die down towards the shore.
float _rising(float deep) {
	return smoothstep(0.0, 1.6, deep);
}

/// How the smallest waves slope, and the ones between, both still to be made as steep as they are.
vec2 _ripples(vec2 p) {
	return texture(water_waves, p / 4.0 + vec2(0.021, 0.035) * NOW).rg
			+ texture(water_waves, p.yx / 5.3 - vec2(0.027, 0.012) * NOW).gr - 1.0;
}

vec2 _broad(vec2 p) {
	return texture(water_waves, p / 17.0 + vec2(0.012, 0.02) * NOW).ba
			+ texture(water_waves, p.yx / 23.0 + vec2(-0.011, 0.013) * NOW).ab - 1.0;
}

float _calm(float deep) {
	return mix(0.35, 1.0, smoothstep(0.0, 1.1, deep));
}
