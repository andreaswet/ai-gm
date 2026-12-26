extends Node
## The game's server, as the program knows it (D-394): the same addresses and forms as in a
## browser, answered with what the page would have shown (src/aigm/web/program.py). An answer is a
## Dictionary with "page", the screen to show. Three pages are the program's own: "elsewhere", for
## one that has no screen here yet, "lost", when no server answered, and "failed", when the server
## could not do it.

const SETTINGS := "user://settings.cfg"
const REDIRECTS := 5  ## At most, for one question.
const PATIENCE := 30.0  ## Seconds until a server that says nothing counts as gone.

var address := ""
var _csrf := ""
var _cookies := {}


func _init() -> void:
	var kept := ConfigFile.new()
	if kept.load(SETTINGS) == OK:
		address = kept.get_value("server", "address", "")


## Uses this address from now on, and says what is wrong with it, or nothing. The password goes
## there, so only this computer itself may be asked without encryption.
func choose(typed: String) -> String:
	var wanted := typed.strip_edges().trim_suffix("/")
	if not wanted.contains("://"):
		wanted = "https://" + wanted
	var parts := RegEx.create_from_string("^(https?)://([^/?#@\\s:]+)(:\\d+)?$").search(wanted)
	if not parts:
		return "No server answers at this address."
	if parts.get_string(1) == "http" and parts.get_string(2) not in ["localhost", "127.0.0.1"]:
		return "The address must begin with https://."
	if wanted != address:
		_cookies.clear()
	address = wanted
	return ""


## Keeps the address for the next start. The password is never kept.
func remember() -> void:
	var kept := ConfigFile.new()
	kept.load(SETTINGS)
	kept.set_value("server", "address", address)
	kept.save(SETTINGS)


## Asks for a page, or posts a form to it when there are ``fields``.
func ask(path: String, fields := {}) -> Dictionary:
	var asked := path
	for turn in REDIRECTS:
		var answer := await _send(asked, fields)
		if answer.is_empty():
			return {"page": "lost"}
		if answer.status == 303:
			# Only a place on the same server, so neither the cookie nor a form goes elsewhere.
			if not answer.location.begins_with("/") or answer.location.begins_with("//"):
				break
			asked = answer.location.get_slice("#", 0)
			fields = {}
			continue
		var told = JSON.parse_string(answer.text) if answer.kind.begins_with("application/json") else null
		if told is Dictionary and told.has("page"):
			_csrf = told.csrf
			return told
		if answer.status == 200 and answer.kind.begins_with("text/html"):
			return {"page": "elsewhere", "path": asked}
		break
	return {"page": "failed"}


func _send(path: String, fields: Dictionary) -> Dictionary:
	var request := HTTPRequest.new()
	request.max_redirects = 0
	request.timeout = PATIENCE
	add_child(request)
	var headers := ["Accept: application/json"]
	if _cookies:
		headers.append("Cookie: " + "; ".join(_cookies.keys().map(func(n: String) -> String: return n + "=" + _cookies[n])))
	var failed: Error
	if fields:
		headers.append("Content-Type: application/x-www-form-urlencoded")
		var form := {"csrf": _csrf}
		form.merge(fields)
		failed = request.request(address + path, headers, HTTPClient.METHOD_POST, HTTPClient.new().query_string_from_dict(form))
	else:
		failed = request.request(address + path, headers)
	if failed:
		request.queue_free()
		return {}
	var answer: Array = await request.request_completed
	request.queue_free()
	if answer[0] != HTTPRequest.RESULT_SUCCESS:
		return {}
	var got := {"status": answer[1], "text": answer[3].get_string_from_utf8(), "location": "", "kind": ""}
	for line: String in answer[2]:
		var value := line.get_slice(":", 0)
		var rest := line.substr(value.length() + 1).strip_edges()
		match value.to_lower():
			"location":
				got.location = rest
			"content-type":
				got.kind = rest
			"set-cookie":
				var cookie := rest.get_slice(";", 0)
				_cookies[cookie.get_slice("=", 0)] = cookie.substr(cookie.find("=") + 1)
	return got
