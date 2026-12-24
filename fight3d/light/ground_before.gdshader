shader_type spatial;
// The ground: its colour comes with the mesh, and faint lines show the squares. The alpha is how
// much of the board is left: past its rim the ground fades into the dark around it.

uniform float side = 1.5;
uniform vec3 dark : source_color = vec3(0.055, 0.035, 0.028);

varying vec3 spot;

void vertex() {
	spot = VERTEX;
}

void fragment() {
	vec2 into = abs(fract(spot.xz / side) - 0.5);
	float rim = 0.5 - max(into.x, into.y);
	float soft = max(fwidth(rim), 0.004);
	float on_board = step(0.999, COLOR.a);
	float line = (1.0 - smoothstep(0.008, 0.008 + soft * 1.5, rim)) * on_board;
	ALBEDO = COLOR.rgb * (1.0 - 0.28 * line) * COLOR.a;
	EMISSION = dark * (1.0 - COLOR.a);
	ROUGHNESS = 0.95;
	SPECULAR = 0.2;
}
