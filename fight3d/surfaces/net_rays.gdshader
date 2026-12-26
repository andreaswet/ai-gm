// The light net, first pass: where the waves send the sun. Each pixel is a small patch of the
// water's surface and says how far its light lands from where it would under still water, for each
// metre down (red and green), and how much wider that light gets on the way (blue and alpha).
shader_type canvas_item;
render_mode blend_disabled, unshaded;

#include "res://light/light.gdshaderinc"
#include "res://surfaces/waves.gdshaderinc"
#include "res://surfaces/net.gdshaderinc"

uniform float swell = 1.0;

void fragment() {
	vec2 p = area.xy + UV * area.zw;
	float deep = deep_at(p);
	// The smallest ripples are left out, nearly: they gather the light so close below them that it
	// has spread again before it comes down, and would only break up the lines.
	vec2 slope = (_ripples(p) * 0.1 + _broad(p)) * 0.34 * _calm(deep) + _waves(p, swell * _rising(deep)).yz;
	vec2 off = under(vec3(-slope.x, 1.0, -slope.y)) - under(vec3(0.0, 1.0, 0.0));
	vec2 wider = vec2(dFdx(off.x) / dFdx(p.x), dFdy(off.y) / dFdy(p.y));  // the renderers count y in opposite ways
	COLOR = vec4(off / FARTHEST, wider / WIDEST) * 0.5 + 0.5;
}
