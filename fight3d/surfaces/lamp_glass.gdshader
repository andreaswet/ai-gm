// The clear glass round a flame.
shader_type spatial;
render_mode unshaded;
#include "burning.gdshaderinc"

void fragment() {
	ALBEDO = shown(mix(vec3(0.50, 0.60, 0.55), vec3(0.80, 0.27, 0.045), light_lamps));
	ALPHA = 0.28;
}
