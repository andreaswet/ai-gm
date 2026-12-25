// Sailing on the Map tab (D-238). The server works out courses and voyages; this file draws
// them, plays a voyage back, and tells the server only when the player stopped the ship.
const box = document.querySelector(".map-picture");
const panel = document.querySelector(".sea-panel");
const layer = box.querySelector(".sea-layer");
const picture = layer.querySelector("img");
const ship = layer.querySelector(".sea-ship");
const find = (selector) => panel.querySelector(selector);
const form = find("form");
const main = find(".sea-main");
const others = find(".sea-others");
const sighted = find(".sea-sighted");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const phone = matchMedia("(max-width: 43rem)"); // the map is small there, so it opens zoomed in
const press = matchMedia("(pointer: coarse)").matches ? "Tap" : "Click";
const SPEEDS = { Slow: 1, Normal: 2, Fast: 8 }; // game hours a second
const CLOSE = 0.25; // that much slower with another ship in sight, when the map is near
const MOST_ZOOM = 24;
const LISTED = 4; // more ships in sight than this fold away

let sea = JSON.parse(panel.dataset.sea); // the server's SeaView
let order = null; // {to, via} or {chase} as the player plotted it, or null for the course the ship holds
let course = sea.held; // the CourseView shown
let voyage = null; // the voyage playing: {track, facts, clock, ...}
let problem = "";
let moved = false; // the story went on somewhere else: this page is stale
let busy = false;
let asked = 0;
let along = ""; // who sails with the party, as the player said when the ship left

// --- asking the server ---

async function ask(what, more = {}) {
  const sent = order || {};
  const body = new URLSearchParams({
    csrf: form.elements.csrf.value,
    to: sent.to || "",
    via: (sent.via || []).map((p) => p.join(",")).join(" "),
    chase: sent.chase || "",
    along,
    clock: sea.clock,
    ...more,
  });
  let answer;
  try {
    const reply = await fetch(panel.dataset.url.replace(/plot$/, what), { method: "POST", body, keepalive: true });
    answer = await reply.json();
    if (!reply.ok && !answer.error) throw new Error();
  } catch {
    answer = { error: "the server did not answer. Try again" };
  }
  if (answer && answer.moved) moved = true;
  return answer;
}

async function plot(next) {
  const before = order;
  const mine = (asked += 1);
  order = next;
  const answer = await ask("plot");
  if (mine !== asked) return; // a newer click is on its way
  problem = answer.error ? `No course: ${answer.error}.` : "";
  if (answer.error) order = before;
  else course = answer;
  show();
  main.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
}

function clear() {
  asked += 1;
  order = null;
  course = sea.held;
  problem = "";
  show();
}

// --- playing a voyage back ---

async function sail() {
  busy = true;
  asked += 1;
  along = [...others.querySelectorAll("input:checked")].map((each) => each.value).join(" ");
  const answer = await ask("voyage");
  busy = false;
  if (answer.error) {
    problem = `${sea.ship} stays: ${answer.error}.`;
    return show();
  }
  problem = "";
  course = answer.course;
  voyage = { ...answer, clock: sea.clock, at: 0, last: performance.now() };
  show();
  sighted.querySelector("details").open = false; // so the button stays in view after a pause
  if (voyage.others.length) findShip();
  requestAnimationFrame(frame);
}

function frame(now) {
  if (!voyage || voyage.ended) return;
  const wait = Math.min(1500, now - voyage.last); // a covered window draws no frames
  if (!still.matches || wait >= 1000) {
    const near = layer.querySelector(".sea-other") ? CLOSE : 1;
    const speed = SPEEDS[form.parentElement.querySelector("[name=speed]:checked").value] * near;
    const end = voyage.track.at(-1)[0];
    voyage.clock = Math.min(end, voyage.clock + (Math.max(0, wait) / 1000) * speed * sea.hour);
    voyage.last = now;
    showVoyage();
    if (voyage.clock >= end) return void arrive();
  }
  requestAnimationFrame(frame);
}

// The voyage has played to its end: save it, and let the GM tell what stopped the ship.
async function arrive() {
  await stop();
  if (now.tells) form.requestSubmit();
}

// Save where the ship is. The server sails the same way again up to that time.
async function stop() {
  if (!voyage || voyage.ended) return;
  const until = Math.floor(voyage.clock);
  voyage.ended = true;
  if (until > sea.clock) {
    busy = true;
    const answer = await ask("stop", { until });
    busy = false;
    if (answer.error) {
      voyage = null;
      problem = `The voyage was not saved: ${answer.error}.`;
      return show();
    }
    sea = answer;
    order = null;
    course = sea.held;
  }
  voyage = null;
  show();
}

// --- drawing ---

const view = { zoom: 1, x: 0, y: 0 }; // the layer's scale, and how far it is moved, in px
const points = (line) => line.map((p) => p.slice(0, 2).join(",")).join(" ");

function place() {
  const { clientWidth: wide, clientHeight: high } = box;
  view.x = Math.min(0, Math.max(wide * (1 - view.zoom), view.x));
  view.y = Math.min(0, Math.max(high * (1 - view.zoom), view.y));
  layer.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.zoom})`;
  layer.style.setProperty("--zoom", view.zoom);
  box.classList.toggle("is-zoomed", view.zoom > 1);
  gather();
}

function zoom(by, x = box.clientWidth / 2, y = box.clientHeight / 2) {
  const next = Math.min(MOST_ZOOM, Math.max(1, view.zoom * by));
  view.x = x - ((x - view.x) * next) / view.zoom;
  view.y = y - ((y - view.y) * next) / view.zoom;
  view.zoom = next;
  place();
}

function centre([x, y]) {
  view.x = box.clientWidth * (0.5 - (x / 100) * view.zoom);
  view.y = box.clientHeight * (0.5 - (y / 100) * view.zoom);
  place();
}

function follow([x, y]) {
  const left = view.x + (x / 100) * box.clientWidth * view.zoom;
  const top = view.y + (y / 100) * box.clientHeight * view.zoom;
  const inside = (n, size) => n >= 24 && n <= size - 24;
  if (!inside(left, box.clientWidth) || !inside(top, box.clientHeight)) centre([x, y]);
}

function draw(at, wake = []) {
  ship.style.setProperty("--x", `${at[0]}%`);
  ship.style.setProperty("--y", `${at[1]}%`);
  const line = course ? points(course.line) : "";
  layer.querySelector(".sea-halo").setAttribute("points", line);
  layer.querySelector(".sea-course").setAttribute("points", line);
  layer.querySelector(".sea-wake").setAttribute("points", points(wake));
}

function drawPoints() {
  for (const old of layer.querySelectorAll(".sea-point")) old.remove();
  for (const [x, y] of (order && order.via) || []) {
    const point = document.createElement("span");
    point.className = "map-marker sea-point";
    point.style.cssText = `--x: ${x}%; --y: ${y}%`;
    ship.before(point);
  }
}

// The other ships in sight (D-248): numbered as in the list, moving along with a voyage.
function drawOthers() {
  const spots = voyage
    ? voyage.others.filter(([, track]) => track.at(-1)[0] >= voyage.clock).map(([id, track]) => [id, spotOn(track)])
    : sea.sights.map((each) => [each.id, each.at]);
  const chips = new Map([...layer.querySelectorAll(".sea-other")].map((chip) => [chip.dataset.id, chip]));
  for (const [id, at] of spots) {
    let chip = chips.get(id);
    chips.delete(id);
    if (!chip) {
      chip = document.createElement("span");
      chip.className = "map-marker sea-other";
      chip.dataset.id = id;
      chip.ariaHidden = "true"; // the list says it
      ship.before(chip);
    }
    const n = sea.sights.findIndex((each) => each.id === id);
    chip.dataset.number = n + 1;
    chip.title = sea.sights[n]?.name || "";
    chip.at = at;
    chip.style.cssText = `--x: ${at[0]}%; --y: ${at[1]}%`;
    chip.classList.toggle("is-picked", id === picked());
  }
  for (const chip of chips.values()) chip.remove();
  gather();
}

// Chips that would cover each other show as one, with how many it stands for.
function gather() {
  const shown = [];
  for (const chip of layer.querySelectorAll(".sea-other")) {
    const [x, y] = [chip.at[0] * box.clientWidth, chip.at[1] * box.clientHeight].map((n) => (n * view.zoom) / 100);
    const near = shown.find((other) => Math.hypot(other.x - x, other.y - y) < 24);
    if (near) near.chips.push(chip);
    else shown.push({ x, y, chips: [chip] });
    chip.hidden = Boolean(near);
  }
  for (const { chips } of shown) {
    chips[0].textContent = chips.length > 1 ? `×${chips.length}` : chips[0].dataset.number;
    chips[0].classList.toggle("is-picked", chips.some((chip) => chip.dataset.id === picked()));
  }
}

// Where a track of [clock, x, y] marks is at the voyage's clock.
function spotOn(track) {
  const after = track.findIndex(([when]) => when > voyage.clock);
  if (after === 0) return track[0].slice(1);
  const [a, b] = [track.at(after < 0 ? -1 : after - 1), track.at(after)];
  const part = b[0] > a[0] ? (voyage.clock - a[0]) / (b[0] - a[0]) : 0;
  return [a[1] + (b[1] - a[1]) * part, a[2] + (b[2] - a[2]) * part];
}

// How long a line is on the picture, whose percents are not square.
function long(line) {
  const shape = picture.naturalHeight / picture.naturalWidth || 1;
  let sum = 0;
  for (let i = 1; i < line.length; i += 1)
    sum += Math.hypot(line[i][0] - line[i - 1][0], (line[i][1] - line[i - 1][1]) * shape);
  return sum;
}

function showVoyage() {
  const { track, clock } = voyage;
  while (voyage.at < track.length - 2 && track[voyage.at + 1][0] <= clock) voyage.at += 1;
  const a = track[voyage.at];
  const b = track[Math.min(voyage.at + 1, track.length - 1)];
  const part = b[0] > a[0] ? Math.min(1, (clock - a[0]) / (b[0] - a[0])) : 1;
  const at = [a[1] + (b[1] - a[1]) * part, a[2] + (b[2] - a[2]) * part];
  const wake = [...track.slice(0, voyage.at + 1).map((mark) => mark.slice(1, 3)), at];
  draw(at, wake);
  drawOthers();
  if (layer.querySelector(".sea-other")) centre(at);
  else follow(at);
  find(".sea-where").textContent = `At sea · ${(part < 1 ? a : b)[3]}`;
  const left = Math.max(0, course.length * (1 - long(wake) / (long(course.line) || 1)));
  find(".sea-plan").textContent = `${far(Math.round(left))} left · ${there()}`;
  sighted.querySelector("legend").textContent = inSight();
  const facts = voyage.facts.findLast(([when]) => when <= clock);
  showFacts(facts ? facts[1] : sea.facts);
}

function showFacts(facts) {
  const list = find(".sea-facts");
  const text = JSON.stringify(facts);
  if (list.dataset.shown === text) return;
  list.dataset.shown = text;
  list.replaceChildren(
    ...facts.map(([label, value]) => {
      const row = document.createElement("div");
      const [name, says] = [document.createElement("dt"), document.createElement("dd")];
      name.textContent = label;
      says.textContent = value;
      row.append(name, says);
      return row;
    }),
  );
}

// --- the panel ---

const there = () => {
  const later = voyage && voyage.arrivals.findLast(([when]) => when <= voyage.clock); // the weather changed
  return `${course.chase ? "alongside" : "arrives"} ${later ? later[1] : course.arrival}`;
};
const far = (n) => `${n} ${n === 1 ? course.unit.replace(/s$/, "") : course.unit}`;
const picked = () => (order ? order.chase : course && course.chase) || "";

function inSight() {
  const many = voyage ? layer.querySelectorAll(".sea-other").length : sea.sights.length;
  return voyage ? `${many} in sight` : `In sight (${many})`;
}

// What the page offers now: the main button's words, what it does, and the lines around it.
function offer() {
  const closing = course && course.chase && `Closing in on ${course.bound}`;
  const bound = course && (closing || (course.bound ? `Course for ${course.bound}` : "Course to open water"));
  const plan = course && `${bound}: ${far(course.length)}, ${course.takes} · ${there()}`;
  const hint = `${press} the water to add a point on the way.`;
  const plotting = { hint, plan, open: true };
  const leaving = others.querySelector("input:not(:checked)") && "Leave them and set sail";
  if (moved) return { news: ["The story has moved on."], button: "Show the ship now", act: "load" };
  if (voyage)
    return {
      news: [closing || `Sailing${course.bound ? ` for ${course.bound}` : ""}`],
      button: "Pause",
      act: "stop",
      hint: "Pause to change course.",
      sailing: true,
    };
  if (order) return { ...plotting, button: leaving || "Set sail", act: "sail" };
  if (sea.stop === "met")
    return {
      news: sea.lines,
      button: "Back to the story",
      say: sea.tell,
      tells: true,
      hint: "The GM tells what it is.",
    };
  if (sea.refusal)
    return {
      news: [...sea.lines, `${sea.refusal}.`],
      button: sea.remedy,
      say: sea.remedy,
      back: !sea.remedy || sea.stop,
      hint: sea.remedy && "The GM plays it as your next turn.",
    };
  if (sea.tell)
    return {
      news: sea.lines,
      button: "Back to the story",
      say: sea.tell,
      tells: true,
      hint: "The GM tells what happens here. Or plot a course to sail on.",
      open: true,
    };
  if (course)
    return { ...plotting, news: sea.lines, button: leaving || (sea.stop ? "Sail on" : "Set sail"), act: "sail" };
  const choose = sea.under
    ? "Choose a port the captain allows."
    : `Choose a place or ${press.toLowerCase()} the water to plot a course.`;
  return { news: sea.lines, hint: choose, open: true };
}

// The people of the scene who don't travel with the party: the player says who sails along.
function askWho() {
  const who = JSON.stringify(sea.others);
  if (others.dataset.shown === who) return;
  others.dataset.shown = who;
  others.querySelector("div").replaceChildren(
    ...sea.others.map(([id, name]) => {
      const [label, tick] = [document.createElement("label"), document.createElement("input")];
      Object.assign(tick, { type: "checkbox", value: id });
      label.append(tick, name);
      return label;
    }),
  );
}
others.addEventListener("change", () => show());

// The ships in sight: one pick to close in on, or plain lines when no order can be given.
function listOthers() {
  const open = Boolean(now.open);
  sighted.hidden = !(voyage ? voyage.others : sea.sights).length;
  sighted.disabled = busy;
  sighted.classList.toggle("is-sailing", Boolean(voyage));
  sighted.querySelector("legend").textContent = inSight();
  sighted.querySelector(".section-note").hidden = !open;
  const [first, fold] = [sighted.querySelector("div"), sighted.querySelector("details")];
  const deep = sea.sights.findIndex(({ id }) => id === picked());
  const what = JSON.stringify([open, deep >= LISTED && deep, sea.sights]);
  if (sighted.dataset.shown !== what) {
    sighted.dataset.shown = what;
    const rows = sea.sights.map(({ id, name, off, does }, i) => {
      const row = document.createElement(open ? "label" : "p");
      const [number, words, note] = ["span", "span", "small"].map((tag) => document.createElement(tag));
      number.className = "sea-number";
      number.ariaHidden = "true";
      number.textContent = i + 1;
      note.textContent = `${off} · ${does}`;
      words.append(name, " ", note);
      if (open) {
        const tick = document.createElement("input");
        Object.assign(tick, { type: "radio", name: "chase", value: id });
        row.append(tick);
      }
      row.append(number, words);
      return row;
    });
    // A pick from under the fold stands in the open, so the fold can stay shut.
    const out = deep < LISTED ? rows.slice(0, LISTED) : [...rows.slice(0, LISTED - 1), rows[deep]];
    const rest = rows.filter((row) => !out.includes(row));
    const held = sighted.contains(document.activeElement) && document.activeElement.value;
    first.replaceChildren(...out);
    fold.hidden = !rest.length;
    fold.querySelector("summary").textContent = `More in sight (${rest.length})`;
    fold.querySelector("div").replaceChildren(...rest);
    if (held) rowOf(held)?.focus();
  }
  for (const tick of sighted.querySelectorAll("input")) tick.checked = tick.value === picked();
}
const rowOf = (id) => [...sighted.querySelectorAll("input")].find((tick) => tick.value === id);
sighted.addEventListener("change", (event) => plot({ chase: event.target.value }));
sighted.addEventListener("keydown", (event) => event.key === "Enter" && event.target.type === "radio" && event.preventDefault());
others.addEventListener("keydown", (event) => event.key === "Enter" && event.preventDefault()); // it would set sail

let now = {};
function show() {
  askWho();
  const held = panel.contains(document.activeElement) && document.activeElement;
  now = offer();
  const where = sea.port ? `In port at ${sea.port}` : sea.stop && !order ? "Stopped at sea" : "At sea";
  if (!voyage) {
    find(".sea-where").textContent = `${where} · ${sea.time}`;
    find(".sea-plan").textContent = now.plan || "";
    showFacts(sea.facts);
    draw(sea.at);
    drawOthers();
  }
  drawPoints();
  listOthers();
  // Read the plotted course out, but not the miles that tick by.
  find(".sea-says").textContent = voyage ? "" : now.plan || "";
  if (moved) problem = "";
  const news = [...(problem ? [problem] : []), ...(voyage ? [] : sea.warnings), ...(now.news || [])];
  const told = find(".sea-news");
  if (told.dataset.shown !== news.join("\n")) {
    told.dataset.shown = news.join("\n");
    told.replaceChildren(
      ...news.map((line, i) => {
        const p = document.createElement("p");
        p.textContent = line;
        if (problem && i === 0) p.className = "notice";
        return p;
      }),
    );
  }
  main.hidden = !now.button;
  main.textContent = now.button || "";
  form.elements.action.value = now.say || "";
  find("[data-sea-undo]").hidden = !(now.open && order && order.via && order.via.length);
  find("[data-sea-clear]").hidden = !(now.open && order);
  find(".sea-speed").hidden = !now.sailing;
  find(".sea-hint").textContent = now.hint || "";
  others.hidden = !(sea.others.length && now.act === "sail");
  others.disabled = busy;
  find(".sea-back").hidden = !(now.back || !others.hidden);
  if (held && held.closest("[hidden]") && !main.hidden) main.focus(); // its control is gone
  told.closest("figure").classList.toggle("is-plotting", Boolean(now.open));
}

form.addEventListener("submit", (event) => {
  if (now.say && !busy) {
    busy = true;
    main.textContent = "The GM is telling the story…";
    main.setAttribute("aria-busy", "true");
    find(".sea-says").textContent = main.textContent;
    find(".sea-hint").textContent = "";
    return; // a turn, played as if typed
  }
  event.preventDefault();
  if (busy) return;
  if (now.act === "sail") sail();
  else if (now.act === "stop") stop();
  else if (now.act === "load") location.reload();
});
find("[data-sea-clear]").addEventListener("click", () => {
  if (busy) return; // a voyage on this course is on its way
  clear();
  (main.hidden ? box : main).focus();
});
find("[data-sea-undo]").addEventListener("click", () => {
  if (busy) return;
  const via = order.via.slice(0, -1);
  if (via.length || order.to) plot({ to: order.to, via });
  else clear();
});
let speed = null;
try {
  speed = localStorage.getItem("sea-pace");
} catch {
  // Storage can be blocked; the voyage still plays, at Normal.
}
for (const radio of panel.querySelectorAll("[name=speed]")) {
  radio.checked = radio.value === (speed || "Normal");
  radio.addEventListener("change", () => {
    try {
      localStorage.setItem("sea-pace", radio.value);
    } catch {
      // The choice still works for this page.
    }
  });
}

// --- the map: choose, drag, zoom ---

const details = document.querySelector(".map-details");
function read(id) {
  details.dataset.picked = "";
  for (const text of details.querySelectorAll(".map-place")) {
    text.toggleAttribute("data-shown", text.id === `map-place-${id}`);
    text.removeAttribute("data-current");
  }
}

// A mouse or one finger drags the map, two fingers zoom it. `hands` are the pointers down.
const hands = new Map();
let drag = null; // {far, hold}: whether it moved the map, and where it took hold of it
function hold() {
  const [a, b = a] = [...hands.values()];
  const [x, y] = [(a.x + b.x) / 2, (a.y + b.y) / 2];
  return { x, y, apart: Math.hypot(a.x - b.x, a.y - b.y), view: { ...view } };
}
// Dots close together overlap, and the browser gives a click to the one drawn last: the dot
// whose middle is nearest is the one meant. A key press has no place, so it keeps its own.
function nearest(event) {
  const own = event.target.closest(".map-dot");
  if (!own || !event.detail) return own;
  const apart = (dot) => {
    const edge = dot.getBoundingClientRect();
    return Math.hypot(edge.x + edge.width / 2 - event.clientX, edge.y + edge.height / 2 - event.clientY);
  };
  return [...layer.querySelectorAll(".map-dot")].reduce((best, dot) => (apart(dot) < apart(best) ? dot : best), own);
}
box.addEventListener("dragstart", (event) => event.preventDefault());
box.addEventListener("pointerdown", (event) => {
  if (event.button !== 0) return;
  if (event.isPrimary) hands.clear();
  hands.set(event.pointerId, { x: event.clientX, y: event.clientY });
  drag = { far: hands.size > 1, hold: hold() };
});
box.addEventListener("pointermove", (event) => {
  if (!drag || !hands.has(event.pointerId)) return;
  hands.set(event.pointerId, { x: event.clientX, y: event.clientY });
  const [from, to] = [drag.hold, hold()];
  const slack = event.pointerType === "mouse" ? 5 : 10;
  if (!drag.far && Math.hypot(to.x - from.x, to.y - from.y) <= slack) return;
  if (!drag.far) box.setPointerCapture(event.pointerId);
  drag.far = true;
  const edge = box.getBoundingClientRect();
  Object.assign(view, from.view, { x: from.view.x + to.x - from.x, y: from.view.y + to.y - from.y });
  zoom(from.apart ? to.apart / from.apart : 1, to.x - edge.left, to.y - edge.top);
});
for (const end of ["pointerup", "pointercancel"])
  box.addEventListener(end, (event) => {
    hands.delete(event.pointerId);
    if (drag && hands.size) drag.hold = hold();
  });
box.addEventListener(
  "click",
  (event) => {
    const dragged = drag && drag.far && event.detail; // a key press on a dot has no detail
    drag = null;
    const chip = event.target.closest(".sea-other");
    if (chip && !dragged) {
      if (chip.textContent.startsWith("×")) {
        if (view.zoom < MOST_ZOOM) return centreOn(chip.at, 2);
        return rowOf(chip.dataset.id)?.focus(); // they sail as one: the list tells them apart
      }
      if (!busy && now.open) plot({ chase: chip.dataset.id });
      return;
    }
    const dot = nearest(event) || event.target.closest(".map-area");
    if (dot) event.preventDefault();
    if (dragged) return event.preventDefault();
    const id = dot && dot.hash.replace("#map-place-", "");
    if (id) read(id);
    // A circle is water to sail on too: a click in it plots there; a key press only reads (D-257).
    const area = dot && dot.matches(".map-area") && event.detail;
    if (busy || !now.open || (dot && !area && !sea.ports.includes(id))) return;
    const { to = "", via = [] } = order || {};
    if (dot && !area) return void plot({ to: id, via });
    const shape = layer.getBoundingClientRect();
    const spot = [
      (100 * (event.clientX - shape.left)) / shape.width,
      (100 * (event.clientY - shape.top)) / shape.height,
    ].map((n) => Number(n.toFixed(3)));
    plot({ to, via: [...via, spot] });
  },
);
box.addEventListener(
  "wheel",
  (event) => {
    if (event.ctrlKey || (event.deltaY > 0 && view.zoom === 1)) return; // the page's own
    event.preventDefault();
    const edge = box.getBoundingClientRect();
    zoom(event.deltaY < 0 ? 1.2 : 1 / 1.2, event.clientX - edge.left, event.clientY - edge.top);
  },
  { passive: false },
);
const KEYS = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] };
box.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (KEYS[event.key] && view.zoom > 1) {
    view.x += KEYS[event.key][0];
    view.y += KEYS[event.key][1];
    place();
  } else if (event.key === "+" || event.key === "=") zoom(1.2);
  else if (event.key === "-") zoom(1 / 1.2);
  else if (event.key === "0") zoom(1 / MOST_ZOOM);
  else return;
  event.preventDefault();
});
function centreOn(at, by) {
  zoom(by);
  centre(at);
}
// Show the ship, near enough to tell the others in sight apart.
function findShip() {
  const { clientWidth: wide, clientHeight: high } = box;
  const far = sea.sights.map(({ at }) => Math.hypot((at[0] - sea.at[0]) * wide, (at[1] - sea.at[1]) * high) / 100);
  const fits = far.length ? (0.3 * Math.min(wide, high)) / Math.max(1, ...far) : 3;
  const next = far.length ? Math.max(3, fits) : Math.max(3, view.zoom);
  centreOn([parseFloat(ship.style.getPropertyValue("--x")), parseFloat(ship.style.getPropertyValue("--y"))], next / view.zoom);
}
document.querySelector(".sea-tools").addEventListener("click", (event) => {
  const how = event.target.closest("button")?.dataset.zoom;
  if (how === "in") zoom(1.5);
  else if (how === "out") zoom(1 / 1.5);
  else if (how === "whole") zoom(1 / MOST_ZOOM);
  else if (how === "ship") findShip();
});
new ResizeObserver(place).observe(box);
if (sea.remedy) ship.hidden = true; // the marker shows the party, which is ashore
show();
function fit() {
  box.style.setProperty("--shape", picture.naturalWidth / picture.naturalHeight);
  if (phone.matches || sea.sights.length) findShip();
}
if (picture.complete) fit();
else picture.addEventListener("load", fit);

// Leaving the page stops the ship where it is, and saves it before the next page loads.
document.addEventListener("visibilitychange", () => document.hidden && stop());
addEventListener("pagehide", stop);
addEventListener("pageshow", (event) => event.persisted && location.reload());
document.addEventListener("click", async (event) => {
  const link = event.target.closest("a[href]");
  if (!link || !voyage || link.closest(".map-picture") || event.ctrlKey || event.metaKey) return;
  event.preventDefault();
  await stop();
  location.href = link.href;
});


