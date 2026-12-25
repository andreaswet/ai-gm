// A flame, and by day the wick and the wax that are left of it.
shader_type spatial;
render_mode unshaded;
#include "burning.gdshaderinc"

void fragment() {
	ALBEDO = shown(mix(vec3(0.55, 0.42, 0.22), vec3(2.6, 1.15, 0.26), light_lamps));
}
