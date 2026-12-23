// For the checks: the outside of a model blue, its inside pink. Pink that shows is a hole.
shader_type spatial;
render_mode unshaded, cull_disabled;

void fragment() {
	ALBEDO = FRONT_FACING ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 1.0);
}
