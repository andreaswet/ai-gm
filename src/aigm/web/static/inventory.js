// The Inventory page (D-248). Everything works without this file: things are links and moves
// are forms. This chooses a thing at once, moves things without leaving the page, and adds
// the keyboard, dragging and the mark on things that are new.
const hold = () => document.getElementById("hold");
const things = () => [...hold().querySelectorAll("a.thing")];
const byKey = (key) => things().find((thing) => thing.dataset.key === key);
const mainMove = () => hold().querySelector(".regard:not([hidden]) [data-main]");

// One stop for the Tab key: the chosen thing. The arrow keys go to the others.
function oneStop() {
  for (const thing of things()) thing.tabIndex = thing.hasAttribute("aria-current") ? 0 : -1;
}
function choose(thing, focus = true) {
  for (const each of things()) each.toggleAttribute("aria-current", false);
  thing.setAttribute("aria-current", "true");
  for (const one of hold().querySelectorAll(".regard")) one.hidden = one.dataset.for !== thing.dataset.key;
  oneStop();
  if (focus) thing.focus({ preventScroll: true });
  // In one column the chosen thing's words are above the pack.
  const oneColumn = getComputedStyle(hold()).display !== "grid";
  (oneColumn ? hold().querySelector(".look") : thing).scrollIntoView({ block: oneColumn ? "start" : "nearest" });
  markSeen(thing);
  history.replaceState(null, "", thing.href);
}

// What a hero gained since the player last looked has a mark until it is chosen.
const seenKey = () => `aigm-seen:${hold().dataset.campaign}:${hold().dataset.hero}`;
function readSeen() {
  try { return JSON.parse(localStorage.getItem(seenKey())); } catch { return null; }
}
function saveSeen(names) {
  try { localStorage.setItem(seenKey(), JSON.stringify([...names])); } catch { /* no storage */ }
}
function markNew() {
  const names = things().map((thing) => thing.dataset.name);
  const seen = readSeen();
  if (!Array.isArray(seen)) return saveSeen(names);
  for (const thing of things()) thing.classList.toggle("is-new", !seen.includes(thing.dataset.name));
  // Forget what is gone, so it is new again when it comes back.
  saveSeen(seen.filter((name) => names.includes(name)));
}
function markSeen(thing) {
  if (!thing.classList.contains("is-new")) return;
  for (const each of things()) if (each.dataset.name === thing.dataset.name) each.classList.remove("is-new");
  saveSeen(new Set([...(readSeen() ?? []), thing.dataset.name]));
}

// Put the server's page in place of this one, keeping the place of the scroll and the focus.
function show(html, refocus) {
  const next = new DOMParser().parseFromString(html, "text/html").getElementById("hold");
  if (!next) return false;
  const old = hold();
  const scroll = old.querySelector(".pack-things").scrollTop;
  const layers = [...old.querySelectorAll(".figure img")].map((img) => img.getAttribute("src"));
  const place = things().findIndex((thing) => thing.hasAttribute("aria-current"));
  const was = things()[place]?.dataset.name;
  old.replaceWith(next);
  next.querySelector(".pack-things").scrollTop = scroll;
  if (old.dataset.hero === next.dataset.hero) {
    for (const img of next.querySelectorAll(".figure img")) {
      if (!layers.includes(img.getAttribute("src"))) img.classList.add("put-on");
    }
  }
  // A status line speaks only when its words change after it is on the page.
  const status = next.querySelector(".said p");
  const words = status.textContent;
  status.textContent = "";
  requestAnimationFrame(() => { status.textContent = words; });
  markNew();
  oneStop();
  let chosen = next.querySelector("a.thing[aria-current]");
  if (chosen && old.dataset.hero === next.dataset.hero && chosen.dataset.name !== was) {
    // The thing is gone from here: choose what stands in its place.
    chosen = things()[Math.min(place, things().length - 1)];
    choose(chosen, false);
  }
  if (chosen) markSeen(chosen);
  (refocus === "main" ? mainMove() ?? chosen : chosen)?.focus({ preventScroll: true });
  return true;
}

let busy = false;
async function send(url, options, refocus) {
  if (busy) return;
  busy = true;
  hold().classList.add("is-busy");
  try {
    const answer = await fetch(url, options);
    if (!show(await answer.text(), refocus)) location.assign(answer.url);
    else if (answer.ok) history.replaceState(null, "", answer.url);
  } catch {
    const status = hold().querySelector(".said p");
    status.className = "is-wrong";
    status.textContent = "That didn’t get through. Try again.";
  } finally {
    busy = false;
    hold().classList.remove("is-busy");
  }
}
function press(button) {
  const form = button.form;
  if (!form) return location.assign(button.href);  // Use, on the Play tab
  if ("fighting" in hold().dataset && !button.value.startsWith("undo")) {
    if (busy) return;  // it plays a turn, and the next page is the story
    busy = true;
    hold().classList.add("is-busy");
    hold().querySelector(".said p").textContent = "Playing the turn…";
    const move = Object.assign(document.createElement("input"), { type: "hidden", name: "move", value: button.value });
    form.append(move);
    return form.submit();
  }
  const refocus = document.activeElement === button && "main" in button.dataset ? "main" : "thing";
  send(form.action, { method: "POST", body: new FormData(form, button) }, refocus);
}

document.addEventListener("submit", (event) => {
  if (!hold().contains(event.target) || !event.submitter) return;
  event.preventDefault();
  press(event.submitter);
});
document.addEventListener("click", (event) => {
  if (event.ctrlKey || event.metaKey || event.shiftKey) return;
  const thing = event.target.closest("a.thing");
  if (thing) {
    event.preventDefault();
    // Enter on the chosen thing does its main move; so does a second click soon after.
    const again = thing.hasAttribute("aria-current") && (event.detail === 0 || event.detail === 2);
    if (again && mainMove()?.form) press(mainMove());
    else choose(thing);
    return;
  }
  const hero = event.target.closest(".heroes a");
  if (hero) {
    event.preventDefault();
    send(hero.href, {}, "thing");
  }
});

// Arrow keys go to the nearest thing that way, up and down among what is worn or the pack; 1 to 9 pick a hero; Escape goes back to Play.
const WAYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
function nearest(from, [x, y]) {
  const box = from.getBoundingClientRect();
  const middle = (b) => [b.left + b.width / 2, b.top + b.height / 2];
  const [fx, fy] = middle(box);
  let best = null, least = Infinity;
  for (const each of things()) {
    const [tx, ty] = middle(each.getBoundingClientRect());
    const along = (tx - fx) * x + (ty - fy) * y;
    if (each === from || along < 8 || (y && !each.closest(".worn") !== !from.closest(".worn"))) continue;
    const far = along + 3 * Math.abs((tx - fx) * y + (ty - fy) * x);
    if (far < least) [best, least] = [each, far];
  }
  return best;
}
document.addEventListener("keydown", (event) => {
  if (event.target.closest("input, select, textarea, dialog") || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "Escape") return location.assign(hold().dataset.play);
  if (/^[1-9]$/.test(event.key)) return hold().querySelectorAll(".heroes a")[event.key - 1]?.click();
  const way = WAYS[event.key];
  if (!way || event.target.closest(".regard-words")) return;  // there they scroll the words
  const from = event.target.closest("a.thing") ?? hold().querySelector("a.thing[aria-current]");
  const to = from && nearest(from, way);
  if (to) {
    event.preventDefault();
    choose(to);
  }
});

// Drag a thing onto the figure to wear it, onto a hero to give it, onto the pack to put it away.
let dragged = null;
const targetOf = (element) => element.closest?.(".wall-side .figure, .worn, .heroes a, .pack");
function dropMove(target) {
  const chosen = hold().querySelector(".regard:not([hidden])");
  if (target.matches(".heroes a")) return chosen.querySelector(`[data-give="${CSS.escape(target.dataset.hero)}"]`);
  const worn = Boolean(dragged.closest(".worn"));
  const main = chosen.querySelector("button[data-main]");
  return target.matches(".pack") === worn ? main : null;
}
document.addEventListener("dragstart", (event) => {
  dragged = event.target.closest?.("a.thing") ?? null;
  if (!dragged) return;
  choose(dragged, false);
  event.dataTransfer.effectAllowed = "move";
  const picture = dragged.querySelector("img");
  event.dataTransfer.setDragImage(picture, picture.width / 2, picture.height / 2);
});
document.addEventListener("dragover", (event) => {
  const target = dragged && targetOf(event.target);
  for (const each of hold().querySelectorAll(".drop-here")) if (each !== target) each.classList.remove("drop-here");
  if (!target || !dropMove(target)) return;
  event.preventDefault();
  target.classList.add("drop-here");
});
document.addEventListener("drop", (event) => {
  const target = dragged && targetOf(event.target);
  const move = target && dropMove(target);
  if (!move) return;
  event.preventDefault();
  press(move);
});
document.addEventListener("dragend", () => {
  dragged = null;
  for (const each of hold().querySelectorAll(".drop-here")) each.classList.remove("drop-here");
});

markNew();
oneStop();
const first = hold().querySelector("a.thing[aria-current]");
if (first) markSeen(first);
