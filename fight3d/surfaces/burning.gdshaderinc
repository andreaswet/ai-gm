// What gives light itself, or stands before something that does. No light falls on it.

#include "res://light/light.gdshaderinc"

/// The finished colour. For a surface without light the browser's renderer wants screen colours.
vec3 shown(vec3 c) {
	c = graded(c);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	c = to_screen(c);
#endif
	return c;
}
