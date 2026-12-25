// The soft light in the air round a lamp: a square that always faces the camera.
shader_type spatial;
render_mode unshaded, blend_add, depth_draw_never, shadows_disabled, cull_disabled;

#include "res://light/light.gdshaderinc"

void vertex() {
	VERTEX *= length(MODEL_MATRIX[0].xyz);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
}

void fragment() {
	float out_ = length(UV * 2.0 - 1.0);
	vec3 c = COLOR.rgb * light_lamps * (pow(max(1.0 - out_, 0.0), 2.6) + 0.9 * exp(-out_ * out_ * 160.0));
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	c = to_screen(to_real(vec3(0.25)) + c) - 0.25;  // it adds up screen colours, so this fits a dark wall best
#endif
	ALBEDO = c;
}
