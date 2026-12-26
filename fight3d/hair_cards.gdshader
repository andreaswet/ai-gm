shader_type spatial;
// Uncomment if the project uses TAA or FSR2. Leave commented for MSAA (4x or more).
//#define HAIR_TAA

#ifdef HAIR_TAA
render_mode cull_disabled, depth_draw_opaque;
#else
render_mode cull_disabled, depth_draw_opaque, alpha_to_coverage;
#endif

// Packed texture, imported as NON-color data (no sRGB), mipmaps on:
//   R = coverage, G = per-hair random ID, B = hair-to-hair occlusion
// UV.y must run from 0 at the root to 1 at the tip.
uniform sampler2D hair_map : filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec3 root_color : source_color = vec3(0.35, 0.21, 0.11);
uniform vec3 tip_color : source_color = vec3(0.45, 0.28, 0.15);
uniform float roughness : hint_range(0.1, 1.0) = 0.35;
uniform float specular : hint_range(0.0, 1.0) = 0.5;
uniform float scatter : hint_range(0.0, 1.0) = 0.5;
uniform float backlit : hint_range(0.0, 1.0) = 0.6;
uniform float ambient : hint_range(0.0, 1.0) = 0.6;
uniform float variation : hint_range(0.0, 1.0) = 0.5;
// How much light one card blocks. Below 1, shadow maps let some light through
// each layer, so thin hair glows and thick hair still goes dark.
uniform float shadow_opacity : hint_range(0.0, 1.0) = 0.45;
uniform float alpha_cutoff : hint_range(0.05, 0.95) = 0.4;

varying vec3 hair_dir;      // view space, along UV.y
varying float card_ao;
varying vec3 hair_tangent;  // set in fragment(), read in light()
varying vec3 hair_color;
varying float hair_rough;
varying float hair_ao;

float hash13(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float sq(float x) { return x * x; }

float gauss(float beta, float x) {
	return exp(-0.5 * x * x / (beta * beta)) / (2.5066283 * beta);
}

float fresnel(float cos_theta, float f0) {
	float m = clamp(1.0 - cos_theta, 0.0, 1.0);
	float m2 = m * m;
	return f0 + (1.0 - f0) * m2 * m2 * m;
}

// T runs root to tip. No dot(N, L) anywhere: the hair model includes it.
vec3 hair_bsdf(vec3 T, vec3 V, vec3 L, vec3 base, float rough, float spec, float shadow) {
	vec3 C = clamp(base, vec3(0.001), vec3(0.99));
	float r = clamp(rough, 0.1, 1.0);
	float vol = clamp(dot(V, L), -1.0, 1.0);
	float sin_l = clamp(dot(T, L), -1.0, 1.0);
	float sin_v = clamp(dot(T, V), -1.0, 1.0);
	float cos_d = max(cos(0.5 * abs(asin(sin_v) - asin(sin_l))), 0.01);
	vec3 lp = L - sin_l * T;
	vec3 vp = V - sin_v * T;
	float cos_phi = clamp(dot(lp, vp) * inversesqrt(dot(lp, lp) * dot(vp, vp) + 1e-4), -1.0, 1.0);
	float cos_half_phi = sqrt(clamp(0.5 + 0.5 * cos_phi, 0.0, 1.0));

	float shift = 0.035;
	float f0 = 0.08 * spec;
	float b = r * r;
	float s = sin_l + sin_v;
	vec3 S = vec3(0.0);

	// R: white highlight, shifted toward the tip
	S += vec3(gauss(b, s + 2.0 * shift) * 0.25 * cos_half_phi
			* fresnel(sqrt(clamp(0.5 + 0.5 * vol, 0.0, 1.0)), f0) * 2.0 * spec);

	// TT: light shining through the hair
	float a = 1.0 / (1.19 / cos_d + 0.36 * cos_d);
	float h = clamp(cos_half_phi * (1.0 + a * (0.6 - 0.8 * cos_phi)), 0.0, 1.0);
	float f_tt = fresnel(cos_d * sqrt(max(1.0 - h * h, 0.0)), f0);
	S += gauss(b * 0.5, s - shift) * exp(-3.65 * cos_phi - 3.98) * sq(1.0 - f_tt)
			* pow(C, vec3(0.5 * sqrt(max(1.0 - sq(h * a), 0.0)) / cos_d)) * backlit;

	// TRT: hair-colored highlight, shifted toward the root
	float f_trt = fresnel(cos_d * 0.5, f0);
	S += gauss(b * 2.0, s - 4.0 * shift) * exp(17.0 * cos_phi - 16.78) * sq(1.0 - f_trt) * f_trt
			* pow(C, vec3(0.8 / cos_d));

	// Multiple scattering: wrapped diffuse, tinted more deeply in shadow
	vec3 nf = V - T * sin_v;
	nf *= inversesqrt(max(dot(nf, nf), 1e-4));
	float wrap = clamp((dot(nf, L) + 1.0) * 0.25, 0.0, 1.0);
	float luma = max(dot(C, vec3(0.2126, 0.7152, 0.0722)), 1e-4);
	S += sqrt(C) * pow(C / luma, vec3(1.0 - shadow)) * (wrap / PI) * scatter;
	return max(S, vec3(0.0));
}

void vertex() {
	hair_dir = (MODELVIEW_MATRIX * vec4(BINORMAL, 0.0)).xyz;
	card_ao = COLOR.r;      // white (1.0) if the mesh has no vertex colors
}

void fragment() {
	vec4 map = texture(hair_map, UV);
	if (IN_SHADOW_PASS && hash13(floor(vec3(FRAGCOORD.xy, VERTEX.z * 1000.0))) > shadow_opacity) {
		discard;
	}

	// The mesh binormal gives a smooth direction. UV derivatives fix its sign,
	// so it always points toward increasing UV.y whatever the exporter did.
	vec3 px = dFdx(VERTEX), py = dFdy(VERTEX);
	vec2 ux = dFdx(UV), uy = dFdy(UV);
	float det = ux.x * uy.y - uy.x * ux.y;
	vec3 along_v = (py * ux.x - px * uy.x) * (det < 0.0 ? -1.0 : 1.0);
	vec3 T = normalize(hair_dir);
	if (dot(T, along_v) < 0.0) T = -T;
	hair_tangent = T;

	hair_color = mix(root_color, tip_color, UV.y) * mix(1.0, 0.7 + 0.6 * map.g, variation);
	hair_rough = clamp(roughness + (map.g - 0.5) * 0.1 * variation, 0.1, 1.0);
	hair_ao = card_ao * map.b;

	// Ambient light only. Direct light is handled in light().
	NORMAL = normalize(VIEW - T * dot(VIEW, T) + 1e-4);
	ALBEDO = mix(hair_color, sqrt(hair_color), 0.35) * hair_ao * ambient;
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;

	// Boost distant mips so hair does not thin out, then sharpen for MSAA.
	float mip = max(textureQueryLod(hair_map, UV).x, 0.0);
	float alpha = map.r * (1.0 + mip * 0.25);
	ALPHA = clamp((alpha - alpha_cutoff) / max(fwidth(alpha), 1e-4) + 0.5, 0.0, 1.0);
#ifdef HAIR_TAA
	ALPHA_HASH_SCALE = 1.0;
#else
	ALPHA_SCISSOR_THRESHOLD = 0.05;
#endif
}

void light() {
	// ATTENUATION holds shadow and distance falloff together. Only a
	// directional light has no falloff, so only there is it a pure shadow.
	float shadow = LIGHT_IS_DIRECTIONAL ? clamp(ATTENUATION, 0.0, 1.0) : 1.0;
	// SPECULAR_LIGHT is not multiplied by ALBEDO, which is what we want.
	SPECULAR_LIGHT += hair_bsdf(hair_tangent, VIEW, LIGHT, hair_color, hair_rough, specular, shadow)
			* LIGHT_COLOR * ATTENUATION * mix(1.0, hair_ao, 0.7);
}
