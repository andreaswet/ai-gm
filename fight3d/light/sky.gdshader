// The air behind everything: the same as the haze in front of it, so the two meet without a line.
shader_type sky;

#include "light.gdshaderinc"

void sky() {
	vec3 c = dithered(graded(air(EYEDIR)), FRAGCOORD.xy);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	c = to_screen(c);  // the browser's renderer shows a sky's colour as it is given
#endif
	COLOR = c;
}
