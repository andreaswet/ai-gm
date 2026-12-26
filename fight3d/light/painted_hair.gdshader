// Hair and whatever else is see-through between its strands. Its pictures are stretched along the
// strands, where the sharper filter leaves a pattern of dots. Its edges are soft.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled, alpha_to_coverage;

#define PICTURE_FILTER filter_linear_mipmap
#define SOFT_EDGES
#include "painted.gdshaderinc"
