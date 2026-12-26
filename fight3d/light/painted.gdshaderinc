// Everything that stands on the board, figures included: a colour from the mesh's corners, a
// painted texture or both, and all light from the scene (D-322). A texture holds colour only.
// painted.gdshader draws whole surfaces with it, painted_hair.gdshader what is see-through.
#include "light.gdshaderinc"

group_uniforms paint;
uniform vec3 tint : source_color = vec3(1.0);
uniform sampler2D colour_map : source_color, PICTURE_FILTER, repeat_enable, hint_default_white;
uniform float corners : hint_range(0.0, 1.0) = 1.0;  // how much the colours in the mesh count
uniform bool corners_are_light = false;  // a glTF model's corners hold real light, a Builder's a screen colour
group_uniforms surface;
uniform sampler2D normal_map : hint_normal, PICTURE_FILTER, repeat_enable;
uniform float relief : hint_range(0.0, 2.0) = 0.0;
// Red: how much of the sky it sees. Green: roughness. Blue: metal. As in a glTF model.
uniform sampler2D surface_map : filter_linear_mipmap, repeat_enable, hint_default_white;
uniform float roughness : hint_range(0.0, 1.0) = 0.9;
uniform float metal : hint_range(0.0, 1.0) = 0.0;
uniform vec3 through : source_color = vec3(0.0);  // the light that a leaf or a sail lets through
group_uniforms figure;
uniform float rim : hint_range(0.0, 1.0) = 0.0;  // light along the outline, so that a figure stands out
uniform float skin : hint_range(0.0, 1.0) = 0.0;  // 1 lets light in and gives it back red
uniform float strokes : hint_range(0.0, 1.0) = 0.0;  // how much the brush breaks up the edge of the shade; the texture's alpha says where

varying vec3 place;
varying vec3 to_eye;
varying vec3 paint;
varying vec3 facing;
varying vec3 surface;
varying float stroke;

void vertex() {
	place = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	to_eye = CAMERA_POSITION_WORLD - place;
}

void fragment() {
	vec4 found = texture(colour_map, UV);
#ifdef SOFT_EDGES
	ALPHA = found.a;
	ALPHA_SCISSOR_THRESHOLD = 0.15;  // see-through where the texture is thinner than this
	ALPHA_ANTIALIASING_EDGE = 0.5;
	ALPHA_TEXTURE_COORDINATE = UV * vec2(textureSize(colour_map, 0));
#endif
	vec3 corner = corners_are_light ? COLOR.rgb : from_corner(COLOR.rgb);
	paint = from_paint(found.rgb) * from_paint(tint) * mix(vec3(1.0), corner, corners);
	stroke = (found.a - 0.5) * strokes;
	vec3 n = NORMAL;
	if (relief > 0.0) {
		// The browser's renderer loses the directions of a mesh that moves with a skeleton, so they
		// are worked out from the picture instead.
		vec3 px = dFdx(VERTEX);
		vec3 py = dFdy(VERTEX);
		vec2 ux = dFdx(UV);
		vec2 uy = dFdy(UV);
		float turn = sign(ux.x * uy.y - ux.y * uy.x);
		vec3 along = (px * uy.y - py * ux.y) * turn;
		along -= n * dot(n, along);
		along /= max(length(along), 1e-20);
		vec3 across = cross(n, along);
		across *= dot(across, (py * ux.x - px * uy.x) * turn) < 0.0 ? -1.0 : 1.0;
		vec2 fine = (texture(normal_map, UV).xy * 2.0 - 1.0) * vec2(relief, -relief);
		n = normalize(along * fine.x + across * fine.y + n * sqrt(max(1.0 - dot(fine, fine), 0.05)));
	}
	surface = texture(surface_map, UV).rgb * vec3(1.0, roughness, metal);
	facing = (INV_VIEW_MATRIX * vec4(n, 0.0)).xyz;
	ALBEDO = vec3(1.0);
}

void light() {
	if (LIGHT_IS_DIRECTIONAL) {
		vec3 lamps = lamp_light(place);
		lamps /= 1.0 + max(lamps.r, max(lamps.g, lamps.b)) / 3.5;  // a face right beside a lamp keeps its colours
		Surface s = Surface(paint, normalize(facing), place, surface.r, surface.g, surface.b, rim, skin, stroke, from_paint(through));
		// Someone must be found at a glance, so at night and in the shade the sky and the ground
		// give a figure a little more than its share.
		float facing_eye = clamp(dot(s.normal, normalize(to_eye)), 0.0, 1.0);
		vec3 shared = mix(light_ground * 1.25, light_sky, s.normal.y * 0.5 + 0.5) * (1.4 + 0.95 * facing_eye);
		float dark = max(clamp((light_lamps - 0.9) / 0.6, 0.0, 1.0), 0.4 * (1.0 - ATTENUATION));
		Extra e = Extra(vec4(shared, step(0.001, rim) * dark), lamps, lamp_way(place), 0.0);
		DIFFUSE_LIGHT += dithered(lit(s, e, to_eye, LIGHT_COLOR / PI, ATTENUATION), FRAGCOORD.xy);
	}
}
