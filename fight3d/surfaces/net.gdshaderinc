// What both passes of the light net share. The way to work it out is from "Fast Real-time Caustics
// from Height Fields" by Cem Yuksel and John Keyser (2009): not following the light down from the
// surface, but asking at each spot of the bottom which patches of the surface above send light there.
// Theirs lies on one flat floor. Here every spot has its own depth, so it also fits a sloping beach.

uniform vec4 area;  // the part of the world that the net covers: its corner along x and z, and its size
uniform float patch_size = 0.03;  // of one pixel, in metres
uniform sampler2D depths : filter_linear, repeat_disable;  // how deep the water is, in metres
uniform vec4 depths_area;

const float FARTHEST = 0.5;  // metres aside for each metre down, the most that a colour can say
const float WIDEST = 4.0;

float deep_at(vec2 p) {
	return texture(depths, (p - depths_area.xy) / depths_area.zw).r;
}

/// How far aside the sun goes under water for each metre down, where the surface faces this way.
vec2 under(vec3 facing) {
	vec3 ray = refract(-normalize(light_sun.xyz), normalize(facing), 1.0 / 1.33);
	return ray.xz / max(-ray.y, 0.1);
}
