// Soft patches in space, 0 to 1, the same at every place each time.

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
