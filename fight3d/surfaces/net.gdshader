// The light net, second pass: how much light each spot of the bottom gets, next to what it would get
// under still water. It adds up the patches of the surface around the one whose light would land
// here if the water were still. A patch whose light has spread covers more ground, but thinner.
shader_type canvas_item;
render_mode blend_disabled, unshaded;

#include "res://light/light.gdshaderinc"
#include "res://surfaces/net.gdshaderinc"

uniform sampler2D rays : filter_nearest, repeat_disable;
const float LEAN = 0.14;  // about as far aside as the waves send the light, for each metre down
const float DEEPEST = 1.28;  // metres. Further down the net stays as it is there, or it would take too many looks

/// Where a patch's light lands this far down, in metres from where it would, and how much wider it is.
vec4 _ray(vec2 uv, float down) {
	return (textureLod(rays, uv, 0.0) * 2.0 - 1.0) * vec4(FARTHEST, FARTHEST, WIDEST, WIDEST) * down;
}

void fragment() {
	vec2 p = area.xy + UV * area.zw;
	vec2 pixel = patch_size / area.zw;
	float deep = deep_at(p);
	float light = 1.0;
	if (deep > 0.01) {
		float lens = min(deep, DEEPEST);
		int reach = int(ceil(lens * LEAN / patch_size));  // patches to each side, 6 at most
		vec2 above = (UV - under(vec3(0.0, 1.0, 0.0)) * deep / area.zw) / pixel;
		// The broad waves lean that whole stretch of water, so look where they really send the light from.
		vec2 from = above - _ray(above * pixel, lens).xy / patch_size;
		vec2 middle = floor(from) + 0.5;
		light = 0.0;
		for (int j = -reach; j <= reach; j++) {
			for (int i = -reach; i <= reach; i++) {
				vec2 at = middle + vec2(float(i), float(j));
				vec4 ray = _ray(at * pixel, lens);
				vec2 wide = max(abs(1.0 + ray.zw), vec2(1.0));
				vec2 there = max(1.0 - abs(at - above + ray.xy / patch_size) / wide, vec2(0.0)) / wide;
				light += there.x * there.y;
			}
		}
	}
	COLOR = vec4(vec3(sqrt(max(light, 0.2) / 8.0)), 1.0);  // some light always finds a way that wasn't looked at
}
