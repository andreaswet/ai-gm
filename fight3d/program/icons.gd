extends RefCounted
## The line icons of src/aigm/web/templates/_line_icon.html, drawn on a 24 x 24 grid.

const SHAPES := {
	"sheet": '<path d="M5 3h14v18H5z"/><circle cx="12" cy="9" r="2.4"/><path d="M8 16.500c.6-4.500 7.400-4.500 8 0"/>',
	"inventory": '<path d="M4.500 9h15l1 11h-17z"/><path d="M8 9V7a4 4 0 0 1 8 0v2M10 13.500h4"/>',
	"map": '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14"/>',
	"abilities": '<path d="M12 2.500l2.200 7.300 7.300 2.200-7.300 2.200L12 21.500l-2.200-7.300L2.500 12l7.300-2.200z"/>',
	"jobs": '<path d="M7 3h13v14.500a3 3 0 0 1-3 3H6a2.500 2.500 0 0 1-2.500-2.500v-1.500H7z"/><path d="M10.500 8h6M10.500 12h6M7 3v13.500h7V18a2.500 2.500 0 0 0 2.500 2.500"/>',
	"rest": '<path d="M7 3h10M7 21h10M8 3c0 5 8 5 8 9s-8 4-8 9M16 3c0 5-8 5-8 9s8 4 8 9"/>',
	"menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
	"send": '<path d="M4 12h15M13 6l6 6-6 6"/>',
	"quill": '<path d="M4 20C6 11 12 4.500 20 4c-.5 7.500-5 12-12 12M4 20l7-8"/>',
	"harm": '<path d="M12 3c3.500 4.500 6 7.800 6 11a6 6 0 0 1-12 0c0-3.200 2.500-6.500 6-11z"/>',
	"strike": '<path d="M5 19L18 6l1.500-3.500L16 4 3 17M3 21l3-3M5 14l5 5"/>',
	"throw": '<path d="M3.500 20C5 11 10 6 18 5.500M14 2.500l5 3-3.500 4.500"/>',
	"shield": '<path d="M12 3l8 2.500v5.500c0 5-3.500 8.500-8 10-4.500-1.500-8-5-8-10V5.500z"/>',
	"treat": '<path d="M9 3.500h6v5.500h5.500v6H15v5.500H9V15H3.500V9H9z"/>',
	"reload": '<path d="M19.500 12a7.500 7.500 0 1 1-2.300-5.400M19.500 3.500v4.500H15"/>',
	"away": '<path d="M4 5v14M20.500 12H8M13 6.500L7.500 12l5.500 5.500"/>',
	"more": '<circle cx="5.500" cy="12" r="1.400"/><circle cx="12" cy="12" r="1.400"/><circle cx="18.500" cy="12" r="1.400"/>',
	"act": '<path d="M8 21v-5l-3.500-4a1.500 1.500 0 0 1 2.300-2L8 11.500V5a1.500 1.500 0 0 1 3 0v5-6a1.500 1.500 0 0 1 3 0v6-4.500a1.500 1.500 0 0 1 3 0V11a1.500 1.500 0 0 1 2.500 1v3.500L17 21"/>',
}
const DRAWN := '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">%s</svg>'

static var _made := {}


## The icon in white, to be coloured where it is shown. It stays sharp at any size of window. A name
## without a drawing gets the open hand.
static func of(called: String, wide := 24) -> Texture2D:
	var key := "%s %d" % [called, wide]
	if not _made.has(key):
		_made[key] = DPITexture.create_from_string(DRAWN % SHAPES.get(called, SHAPES.act), wide / 24.0)
	return _made[key]
