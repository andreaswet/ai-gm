// Optional dark outline: the model drawn again, slightly larger, inside out.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;
uniform vec4 colour : source_color = vec4(0.10, 0.06, 0.07, 1.0);
uniform float width = 0.004;

void vertex() {
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = colour.rgb;
}
