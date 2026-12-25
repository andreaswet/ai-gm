// For the checks: the outside of a model blue, its inside pink. Pink that shows is a hole.
shader_type spatial;
render_mode unshaded, cull_disabled;

uniform sampler2D colour_map : filter_linear_mipmap_anisotropic;
uniform float cut = 0.0;  // hair in strips: what lies behind them counts

void fragment() {
	if (cut > 0.0 && (!FRONT_FACING || texture(colour_map, UV).a < cut)) {
		discard;
	}
	ALBEDO = FRONT_FACING ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 1.0);
}
