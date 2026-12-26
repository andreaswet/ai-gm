// A whole surface, as painted.gdshaderinc paints it.
shader_type spatial;
render_mode ambient_light_disabled, specular_disabled;

#define PICTURE_FILTER filter_linear_mipmap_anisotropic
#include "painted.gdshaderinc"
