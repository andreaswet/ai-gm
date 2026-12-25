// Cel shading for painted characters: light, one half tone and shadow, with clean edges, and
// cast shadows that fall with a hard edge. The numbers come from the art style file.
//
// Godot's Compatibility renderer adds a light with shadows on top of the ambient light after the
// colours are already prepared for the screen, which washes them out. So the sun does the whole
// job here (its shadow side is a tint, not black) and ambient light is switched off.
shader_type spatial;
render_mode specular_disabled, ambient_light_disabled, diffuse_lambert;

uniform sampler2D colour_map : source_color, filter_linear_mipmap_anisotropic;
uniform sampler2D normal_map : hint_normal, filter_linear_mipmap_anisotropic;
uniform sampler2D surface_map : filter_linear_mipmap;
uniform float light_edge = 0.60;     // half-lambert value where full light starts
uniform float shade_edge = 0.42;     // where the deepest shadow starts
uniform float half_tone = 0.50;      // how bright the step between them is
uniform float softness = 0.010;      // width of the step edges
uniform float normal_depth = 1.0;
uniform float crease = 0.25;         // how much corners and creases push towards shadow
uniform vec3 shadow_tint : source_color = vec3(0.65, 0.585, 0.565);
uniform float fold_shade = 0.24;      // how much darker folds the artist drew are, in light and in shadow, so that they never vanish
uniform float fill = 0.22;            // a second, weaker light from the far side, so that backs are not one flat tone
uniform float fill_edge = 0.62;       // where that second light turns to dark: higher shows more folds in the shade
uniform float rim = 0.08;
uniform float gloss = 0.45;          // hard highlight on metal
uniform float fade = 0.0;             // 1 takes all colour out, for grim settings
uniform vec4 flash : source_color = vec4(1.0, 1.0, 1.0, 0.0);

varying float v_open;
varying float v_metal;
varying vec3 v_up;

void vertex() {
	v_up = (VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz;
}

void fragment() {
	vec4 c = texture(colour_map, UV);
	vec3 s = texture(surface_map, UV).rgb;
	c.rgb = mix(c.rgb, vec3(dot(c.rgb, vec3(0.299, 0.587, 0.114))), fade);
	ALBEDO = mix(c.rgb, flash.rgb, flash.a);
	// Godot's Compatibility renderer loses the tangents of every mesh that moves with a skeleton, and with
	// them all fine surface detail. So the directions across the surface are worked out here instead.
	vec3 px = dFdx(VERTEX);
	vec3 py = dFdy(VERTEX);
	vec2 ux = dFdx(UV);
	vec2 uy = dFdy(UV);
	float turn = sign(ux.x * uy.y - ux.y * uy.x);
	vec3 along = (px * uy.y - py * ux.y) * turn;
	vec3 across = (py * ux.x - px * uy.x) * turn;
	vec3 up = NORMAL;
	along -= up * dot(up, along);
	along /= max(length(along), 1e-20);  // a surface without a texture has no direction, and keeps its plain normal
	across = cross(up, along) * (dot(cross(up, along), across) < 0.0 ? -1.0 : 1.0);  // square to it, as the normal map was baked
	vec3 fine = texture(normal_map, UV).xyz * 2.0 - 1.0;
	fine.y = -fine.y;
	fine.xy *= normal_depth;
	NORMAL = normalize(along * fine.x + across * fine.y + up * sqrt(max(1.0 - dot(fine.xy, fine.xy), 0.0)));
	ROUGHNESS = s.g;
	v_open = s.r;
	v_metal = s.b;
}

void light() {
	float nl = dot(NORMAL, LIGHT);
	float w = softness + fwidth(nl) * 0.5;
	float x = nl * 0.5 + 0.5 - (1.0 - v_open) * crease;
	float drawn = smoothstep(0.56, 0.48, v_open) * fold_shade;
	float lit = smoothstep(light_edge - w, light_edge + w, x);
	float band = max(lit, half_tone * smoothstep(shade_edge - w, shade_edge + w, x));
	float edge = step(0.5, pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 4.0));
	float shine = smoothstep(0.90, 0.93, dot(NORMAL, normalize(LIGHT + VIEW))) * v_metal * gloss;
	vec3 colour = LIGHT_COLOR / PI;
	if (LIGHT_IS_DIRECTIONAL) {
		band = min(band, smoothstep(0.35, 0.65, ATTENUATION)) * (1.0 - 1.4 * drawn);
		vec3 back = normalize(2.0 * dot(LIGHT, v_up) * v_up - LIGHT);
		float bounce = smoothstep(fill_edge - w, fill_edge + w, dot(NORMAL, back) * 0.5 + 0.5 - (1.0 - v_open) * crease);
		vec3 shade = shadow_tint * (1.0 + fill * (bounce - 0.35)) * (1.0 - drawn);
		DIFFUSE_LIGHT += colour * (mix(shade, vec3(1.0), band) + (rim * edge + shine) * band);
	} else {
		DIFFUSE_LIGHT += colour * ATTENUATION * (band + shine * band);
	}
}
