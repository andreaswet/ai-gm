// The 3D fight page (D-259). The Godot view draws the fight data and says what the mouse
// points at. This file shows the words, sends a click as the button that does the same, lets
// the view act out what the rules answered, and then puts the server's next page in place.
// On the pirate game's play screens (D-354) it drives the Play page the same way: #hud is then
// the whole page but the canvas and the menu.
const page = document.querySelector("#fight3d");
const canvas = document.querySelector("#fight-canvas");
const get = (css) => page.querySelector(css);
const stage = page.matches(".stage *");
// What the last press did. A folded story keeps one line of it in sight.
const result = (root = page) =>
  root.querySelector(document.body.hasAttribute("data-folded") ? "#pane-last" : "#f3-result, #latest-turn");
const still = window.matchMedia("(prefers-reduced-motion: reduce)");
// A phone: the layout in fight3d.css, upright or on its side (D-265).
const small = window.matchMedia("(max-width: 79.99rem)");
const narrow = window.matchMedia("(max-width: 63.99rem)"); // the pane is no longer over the view (stage.css)
const sideways = window.matchMedia("(max-width: 79.99rem) and (orientation: landscape) and (max-height: 34rem)");
const FAILED = "The turn could not be completed. Try again.";
const read = (root) => JSON.parse(root.querySelector("#fight-data").textContent);

let view = null; // the Godot view, once it runs
let data = read(document); // the fight as it is shown
let busy = false; // a press is on its way or being acted out
let chosen = null; // the attack picked in the bar, by its button
let pointed = null; // what the mouse points at, or what a finger tapped
let mouse = { x: 0, y: 0, over: false };
let touch = false; // whether a finger or a mouse was used last
let acted = null; // called when the view has acted everything out
let acting = []; // what is being acted out
let hp = {}; // health while it is acted out
let held = null; // the control that had the focus before a press locked them all
let draft = ""; // words typed and not sent, while a roll that waits hides the text field
let seen = []; // what a turn that waits for a choice has shown already

const figure = (id) => data.figures.find((one) => one.id === id);
const said = (words) => { get("#f3-said").textContent = words; };

// -- talking to the server ---------------------------------------------------------------------

async function ask(url, options) {
  try {
    const answer = await fetch(url, options);
    const doc = new DOMParser().parseFromString(await answer.text(), "text/html");
    const hud = doc.querySelector("#hud");
    // The menu is outside #hud, but its Undo names the turn it takes back.
    if (hud) document.querySelector(".settings-undo")?.replaceWith(doc.querySelector(".settings-undo") ?? "");
    if (hud) return { hud, next: read(hud) };
    // The Play page without a stage: what follows, such as a taken ship, isn't on it yet (#1152).
    if (answer.ok && doc.querySelector("#latest-turn")) {
      leave();
      return new Promise(() => {}); // for as long as this page still stands
    }
    return { error: doc.querySelector(".notice")?.textContent.trim() || FAILED };
  } catch {
    return { error: FAILED };
  }
}

function post(form, shown) {
  const body = new URLSearchParams(new FormData(form));
  body.set("shown", shown.turn);
  if (!body.get("actor")) body.set("actor", shown.actor ?? "");
  return ask(form.getAttribute("action"), { method: "POST", body });
}

function lock(on) {
  if (on && !busy) held = focusKey(get("#hud"));
  busy = on;
  page.classList.toggle("busy", on);
  for (const button of page.querySelectorAll("#hud form[data-turn] button")) button.disabled = on;
  tip();
}

function notice(words) {
  get("#hud .f3-notice")?.remove();
  if (!words) return void edges();
  const line = document.createElement("p");
  line.className = "notice f3-notice";
  line.setAttribute("role", "alert");
  (get("#hud .f3-foot") ?? get("#waiting"))?.prepend(line); // no bar while a roll waits
  line.textContent = words;
  edges();
}

async function send(form) {
  if (busy) return;
  lock(true);
  notice("");
  const thinking = form.querySelector(".thinking");
  if (thinking) thinking.textContent = "Thinking…";
  const got = await post(form, data);
  if (got.hud) return show(got, form);
  if (thinking) thinking.textContent = "";
  lock(false);
  notice(got.error);
}

// Each telling is sent once by itself: after a failure or a reload the button is there, as on
// the Play page (D-253).
function firstTry(tell) {
  const key = `${tell.getAttribute("action")} ${tell.dataset.tell}`;
  try {
    if (sessionStorage.getItem("tell-tried") === key) return false;
    sessionStorage.setItem("tell-tried", key);
    return true;
  } catch {
    return false;
  }
}

async function show({ hud, next }, sent) {
  const tell = hud.querySelector("#tell[data-tell]");
  // The GM writes while the figures move.
  const telling = tell && firstTry(tell) ? post(tell, next) : null;
  const events = unseen(next);
  const walked = justWalked(next) && !tell;
  // The die is known for the hero's own first blow only: the page's first roll card with dice.
  const own = next.events.find((one) => one.do === "attack" && one.who === data.actor);
  if (own) own.die = hud.querySelector("#f3-result, #latest-turn")?.dataset.die;
  if (events.length) await act({ ...next, events });
  if (stage && !next.map && !telling) return void leave();
  place(hud, next, sent);
  const refused = get("#hud :is(.f3-foot, .composer) .notice")?.textContent;
  if (refused) said(refused);
  else if (walked) said(`${name(next.actor)} stands on ${figure(next.actor).at}.`);
  else result()?.focus({ preventScroll: true });
  if (telling) await told(telling);
  else lock(false);
}

// The fight is over: the Play page without a board, from its own address.
function leave() {
  window.location.replace(`${page.dataset.home}?told=${data.turn}#latest-turn`);
}

async function told(telling) {
  const tell = get("#tell");
  lock(true);
  tell.querySelector("button").hidden = true;
  tell.querySelector(".thinking").textContent = tell.dataset.says;
  const got = await telling;
  if (got.hud) {
    // A telling that failed is still due: the page then has the reason and the button.
    const failed = got.hud.querySelector("#tell .notice")?.textContent;
    try {
      // An undo brings the same turn number back.
      if (!failed) sessionStorage.removeItem("tell-tried");
    } catch {
      // Then the next telling waits for its button.
    }
    if (stage && !got.next.map && !failed) return void leave();
    place(got.hud, got.next);
    said(failed ?? "The GM has told the round.");
  } else {
    tell.querySelector(".thinking").textContent = "";
    tell.querySelector(".notice").hidden = false;
    tell.querySelector("button").hidden = false;
  }
  lock(false);
}

// What happened, less what was acted out while the same turn waited for a choice (D-259).
function unseen({ turn, events }) {
  const all = events.map((one) => JSON.stringify(one));
  let same = 0;
  while (same < seen.length && all[same] === seen[same]) same += 1;
  seen = all.filter((_, at) => events[at].turn > turn);
  return events.slice(same);
}

// Only the same hero walking: the control used keeps the focus (D-244).
function justWalked(next) {
  return next.map !== null && next.actor === data.actor && next.events.length > 0 &&
    next.events.every((one) => one.do === "opened" || (one.who === data.actor && ["move", "climb"].includes(one.do)));
}

// Put the server's page in place of this one.
function place(hud, next, sent) {
  const old = get("#hud");
  // Words still in the text field stay there, unless they are what was sent.
  const typed = old.querySelector("#action");
  const line = hud.querySelector("#action");
  if (typed) draft = sent?.contains(typed) ? "" : typed.value;
  if (line && draft) {
    line.value = draft;
    if (typed) line.setSelectionRange(typed.selectionStart, typed.selectionEnd);
  }
  const focus = focusKey(old) ?? held;
  held = null;
  const order = old.querySelector("#f3-order");
  const now = document.adoptNode(hud);
  if (order && now.querySelector("#f3-order")) now.querySelector("#f3-order").open = order.open;
  if (small.matches) shut(now, "#f3-told");
  old.replaceWith(now);
  data = next;
  document.dispatchEvent(new Event("placed")); // play.js and stage.js set up what is new
  view?.settle(JSON.stringify(next));
  chosen = null;
  if (focus) (inSight(now.querySelector(focus)) ?? result(now))?.focus({ preventScroll: true });
  fit();
  mark();
}

// A control in a shut fold can't have the focus: the fold's own button then has it.
function inSight(control) {
  let out = control;
  for (let fold = control?.closest("details:not([open])"); fold; fold = fold.parentElement.closest("details:not([open])")) {
    out = fold.querySelector(":scope > summary");
  }
  return out;
}

function focusKey(root) {
  const at = document.activeElement;
  if (!at || !root.contains(at)) return null;
  if (at.closest("#f3-walk")) return "#f3-walk > summary"; // the fold is shut again
  const holder = at.closest("[id], [data-button], [data-hero]");
  if (!holder || holder === root) return null;
  if (holder.dataset.hero) return `[data-hero="${CSS.escape(holder.dataset.hero)}"]`;
  const key = holder.id ? `#${holder.id}` : `[data-button="${CSS.escape(holder.dataset.button)}"]`;
  return at === holder ? key : `${key} ${at.localName}`;
}

// -- acting it out -----------------------------------------------------------------------------

function act(next) {
  hp = Object.fromEntries([...next.figures, ...data.figures].map((one) => [one.id, one.hp]));
  acting = next.events.map((one, at) => (big(next.events, at) ? { ...one, shot: true } : { ...one }));
  if (!view || still.matches || document.hidden) return Promise.resolve();
  page.classList.add("acting");
  get("#f3-acting").hidden = false;
  return new Promise((done) => {
    acted = () => {
      acted = null;
      page.classList.remove("acting", "close");
      get("#f3-acting").hidden = true;
      get("#f3-shot").hidden = true;
      done();
    };
    view.play(JSON.stringify({ ...next, events: acting }));
  });
}

// A close shot is for a blow that fells its target or takes half of all its health.
function big(events, at) {
  const blow = events[at];
  if (blow.do !== "attack" || !blow.hit) return false;
  const rest = events.slice(at + 1);
  const until = rest.findIndex((one) => one.do === "attack");
  const after = until < 0 ? rest : rest.slice(0, until);
  if (after.some((one) => one.do === "fall" && one.who === blow.target && one.how !== "prone")) return true;
  return Boolean(hp[blow.target]) && blow.damage * 2 >= hp[blow.target][1];
}

function name(id) {
  return figure(id)?.name ?? id;
}

function doing(at) {
  const who = acting[at]?.who ?? acting[at + 1]?.who;
  if (!who) return;
  get("#f3-doing").textContent = figure(who)?.party ? `${name(who)} acts…` : "The foes act…";
  // The turn order on the play screens lights whoever moves; the next page puts it right again.
  for (const row of page.querySelectorAll(".turn-order [data-who]")) {
    if (row.dataset.who === who) row.setAttribute("aria-current", "true");
    else row.removeAttribute("aria-current");
  }
}

// The blow lands: what it did rises over the target for a moment, or shows on the shot's card.
function landed({ at, x, y }) {
  const blow = acting[at];
  const id = blow.target ?? blow.who;
  const [now, most] = hp[id] ?? [0, 1];
  hp[id] = [Math.max(0, now - (blow.damage || 0)), most];
  if (blow.shot) {
    get("#f3-shot .f3-damage").textContent = stage ? blow.damage : `${blow.damage} damage`;
    health(id);
    return;
  }
  const float = document.createElement("p");
  float.className = `f3-float${blow.damage ? " hurts" : ""}`;
  float.textContent = blow.damage ? `−${blow.damage}` : blow.hit ? "No damage" : "Miss";
  float.style.left = `${x * 100}%`;
  float.style.top = `${y * 100}%`;
  float.setAttribute("aria-hidden", "true");
  float.addEventListener("animationend", () => float.remove());
  page.append(float);
}

function health(id) {
  const [now, most] = hp[id] ?? [0, 1];
  get("#f3-shot .f3-target span").textContent = `${name(id)} · ${now} / ${most} HP`;
  Object.assign(get("#f3-shot meter"), { max: most, value: now });
}

function shot(at) {
  const open = at >= 0;
  page.classList.toggle("close", open);
  get("#f3-shot").hidden = !open;
  get("#f3-acting").hidden = open || !acted;
  if (!open) return;
  // Its first die large on the play screens, all of them in words on the page of its own.
  const [, sides, face] = acting[at].die?.match(/^(d\d+): (\d+)/) ?? [];
  if (stage) get("#f3-shot .f3-die").replaceChildren(...(face ? [line(face, "main"), line(sides)] : []));
  else get("#f3-shot .f3-die").textContent = acting[at].die ?? "";
  get("#f3-shot .f3-damage").textContent = "";
  health(acting[at].target);
}

// -- the mouse ---------------------------------------------------------------------------------

function rowsFor(id) {
  const rows = data.targets[id] ?? [];
  const first = rows.find((row) => row.button === chosen) ?? rows[0];
  return first ? [first, ...rows.filter((row) => row !== first)] : [];
}

function line(words, kind) {
  const out = document.createElement(kind === "main" ? "strong" : "span");
  if (kind === "muted") out.className = "muted";
  out.textContent = words;
  return out;
}

// What a second tap on the same thing does.
function again(one) {
  if (get("#waiting")) return "";
  if (!one) return "Tap again to walk there";
  if (one.party) return heroLink(one.id) ? `Tap again for ${one.name}'s buttons` : "";
  return rowsFor(one.id).length ? "Tap again to do it" : "";
}

const heroLink = (id) => get(`#hud [data-hero="${CSS.escape(id)}"]:not([aria-current])`);

// What stands beside the mouse, or above the bar for a finger, which would hide it: a square's
// way and what it leaves, or a foe's chances.
function tip() {
  uses();
  const box = get("#f3-tip");
  const lines = [];
  if (pointed && (touch || mouse.over) && !busy) {
    const one = pointed.who && figure(pointed.who);
    if (one) {
      const [now, most] = one.hp ?? [];
      lines.push(line(most ? `${one.name} · ${now} / ${most} HP` : one.name));
      const [first, ...others] = rowsFor(one.id);
      if (first) {
        lines.push(line(`${first.label} · ${first.chance}% to hit`, "main"));
        lines.push(...first.reasons.map((why) => line(why)));
        const more = others.filter((row) => row.button !== first.button);
        lines.push(...more.map((row) => line(`${row.label} · ${row.chance}% to hit`, "muted")));
      }
      if (touch && again(one)) lines.push(line(again(one), "muted"));
    } else if (pointed.square && data.actor) {
      const row = data.reach.find((way) => way.at === pointed.square);
      const { unit } = data.map;
      if (stage) {
        // The ring round End turn shows the rest. Out of reach is worth a word only while Move is open.
        if (row || get("#f3-walk")?.open) lines.push(line(row ? `${row.cost} ${unit}` : "Out of reach this turn"));
      } else {
        lines.push(line(row ? `${row.at} · ${row.cost} ${unit}` : `${pointed.square} · out of reach this turn`));
        if (row) lines.push(line(`${row.left} ${unit} left to move after it`));
      }
      if (row && touch && again()) lines.push(line(again(), "muted"));
    }
  }
  box.hidden = !lines.length;
  box.replaceChildren(...lines);
  box.classList.toggle("touch", touch);
  box.style.translate = "";
  if (!lines.length || touch) return;
  const { offsetWidth: w, offsetHeight: h } = box;
  const foot = get(stage ? ".world-foot" : "#hud .f3-foot")?.getBoundingClientRect().top ?? innerHeight;
  const end = stage ? get(".world").getBoundingClientRect().right : innerWidth;
  const x = mouse.x + 12 + w > end ? mouse.x - 12 - w : mouse.x + 12;
  const y = Math.min(mouse.y + 12, foot - h - 8);
  box.style.translate = `${Math.max(0, x)}px ${Math.max(0, y)}px`;
}

function press({ who, square }) {
  if (busy) return;
  page.classList.add("used");
  if (get("#waiting")) return void notice(stage ? "Answer the waiting roll first." : "Choose below first.");
  const one = who && figure(who);
  if (one?.party) {
    heroLink(who)?.click();
  } else if (one) {
    const [row] = rowsFor(who);
    const forms = [...page.querySelectorAll("#hud form[data-button]")].filter((f) => f.dataset.button === row?.button);
    // Each target has a form of its own, or all share one with a list.
    const list = forms.find((f) => f.dataset.option === undefined && f.elements.option);
    if (list) list.elements.option.value = row.option;
    const form = forms.find((f) => f.dataset.option === row.option) ?? list;
    if (form) send(form);
    else if (!one.lying || one.lying === "prone") notice(`No attack reaches ${one.name}.${stage ? "" : " See Not possible now."}`);
  } else if (data.reach.some((way) => way.at === square)) {
    get("#walk-square").value = square;
    send(get("#walk"));
  }
}

// The rings and the way that go with what is open in the bar.
function mark() {
  const targets = Object.entries(data.targets).filter(([, rows]) => rows.some((row) => row.button === chosen));
  const walk = get("#f3-walk")?.open ? get("#walk-square").value : "";
  view?.mark(JSON.stringify({ targets: targets.map(([id]) => id), square: walk }));
  tip();
}

// The ring round End turn shows how much of the movement left the way pointed at would use.
function uses() {
  const ring = get(".dial-use");
  if (!ring) return;
  const square = pointed?.square ?? (get("#f3-walk")?.open ? get("#walk-square")?.value : null);
  const way = data.reach.find((one) => one.at === square);
  ring.setAttribute("stroke-dasharray", `${way?.cost ?? 0} 9999`);
  ring.setAttribute("stroke-dashoffset", -(way?.left ?? 0));
}

// On a phone the turn order and the telling lie over the board when open.
function shut(root, folds = "#f3-told, #f3-order") {
  for (const fold of root.querySelectorAll(folds)) fold.open = false;
}

// The part of the window no panel covers: left, top, right and bottom.
function edges() {
  const box = (css) => get(css)?.getBoundingClientRect();
  const foot = box("#hud .f3-foot");
  const order = box("#f3-order");
  const story = get("#f3-told")?.open ? box("#f3-told") : null;
  let free = [
    story?.right ?? 0,
    box("#f3-result")?.bottom ?? 0,
    order && get("#f3-order").open ? order.left : innerWidth,
    foot?.top ?? innerHeight,
  ];
  if (stage) {
    const pane = document.body.hasAttribute("data-folded") ? 0 : get(".pane").offsetWidth;
    const world = box(".world");
    const right = narrow.matches ? world.right : innerWidth - pane;
    free = [0, box(".turn-order")?.bottom ?? 0, right, box(".world-foot").top];
  } else if (sideways.matches) {
    free = [Math.max(box(".f3-head").right, box("#f3-result")?.right ?? 0), 0, foot?.left ?? innerWidth, innerHeight];
  } else if (small.matches) {
    const rows = [".f3-head", "#f3-result", "#f3-told > summary", "#f3-order > summary"];
    free = [0, Math.max(...rows.map((css) => box(css)?.bottom ?? 0)), innerWidth, foot?.top ?? innerHeight];
  }
  page.style.setProperty("--f3-top", `${free[1]}px`);
  page.style.setProperty("--f3-bottom", `${innerHeight - free[3]}px`);
  return free;
}

// The camera keeps the fight in that part.
function fit() {
  const [left, top, right, bottom] = edges();
  view?.fit(left / innerWidth, top / innerHeight, right / innerWidth, bottom / innerHeight);
}

for (const kind of ["pointerdown", "pointermove"]) {
  page.addEventListener(kind, (event) => {
    touch = event.pointerType === "touch";
    const over = event.target === canvas;
    if (over !== mouse.over) view?.over(over);
    mouse = { x: event.clientX, y: event.clientY, over };
    if (kind === "pointerdown" && mouse.over && small.matches) shut(page);
    if (kind === "pointerdown" && stage && page.classList.contains("close")) view?.hurry();
    tip();
  });
}
// Godot takes every key while the canvas has the focus, Tab too: it never keeps it.
canvas.addEventListener("focus", () => canvas.blur());
page.addEventListener("submit", (event) => {
  if (!event.target.matches("form[data-turn]")) return;
  event.preventDefault();
  event.target.closest("dialog")?.close();
  if (event.target.id === "tell") {
    if (!busy) told(post(event.target, data));
  } else send(event.target);
});
page.addEventListener("click", async (event) => {
  const opening = !stage && event.target.closest(".f3-pick > summary")?.parentElement;
  if (opening) { // one fold of the bar at a time
    for (const other of page.querySelectorAll(".f3-pick[open]")) if (!other.contains(opening)) other.open = false;
  }
  const hero = event.target.closest("[data-hero]");
  if (hero) {
    event.preventDefault();
    if (busy) return;
    lock(true);
    const got = await ask(hero.getAttribute("href"));
    if (got.hud) place(got.hud, got.next);
    else notice(got.error);
    lock(false);
  } else if (event.target.closest("#f3-skip")) view?.skip();
  else if (event.target.closest("#f3-shot button")) view?.hurry();
});
page.addEventListener("change", (event) => {
  if (event.target.id === "walk-square") mark();
});
// A fold of the bar opens above the bar, over its own button.
function above(fold) {
  if (small.matches) { // fight3d.css places it; one inside another opens below its button
    if (fold.closest(".f3-sheet")) fold.scrollIntoView({ block: "nearest" });
    return;
  }
  const sheet = fold.querySelector(":scope > .f3-sheet");
  const room = Math.max(0, sheet.offsetParent.clientWidth - sheet.offsetWidth);
  sheet.style.insetInlineStart = `${Math.min(fold.offsetLeft, room)}px`;
}

// A fold's toggle doesn't bubble: listen on the way down.
page.addEventListener("toggle", (event) => {
  const fold = event.target;
  if (!stage && fold.matches?.(".f3-pick[open]")) above(fold);
  if (fold.matches?.("details[data-button]")) {
    if (fold.open) chosen = fold.dataset.button;
    else if (chosen === fold.dataset.button) chosen = null;
  }
  if (fold.matches?.("#f3-told, #f3-order")) {
    if (small.matches && fold.open) shut(page, fold.id === "f3-told" ? "#f3-order" : "#f3-told");
    fit();
  }
  mark();
}, true);
document.addEventListener("keydown", (event) => {
  if (acted && ["Escape", " ", "Enter"].includes(event.key)) {
    event.preventDefault();
    if (get("#f3-shot").hidden) view.skip();
    else view.hurry();
  } else if (!stage && event.key === "Escape") {
    const open = [...page.querySelectorAll(".f3-pick[open]")].pop();
    if (!open) return;
    open.open = false;
    open.querySelector("summary").focus();
  }
});
window.addEventListener("resize", fit);

// -- the view ----------------------------------------------------------------------------------

function cannot() {
  view = null;
  acted?.();
  get("#f3-loading").hidden = true;
  if (!stage) get("#f3-cannot").hidden = false; // there the flat board shows instead
  page.dataset.state = "cannot";
}

let slowest = Infinity;
let seconds = 0;
function rate({ frames, draws, triangles }) {
  if (document.hidden) return;
  seconds += 1;
  if (seconds > 3) slowest = Math.min(slowest, frames); // the first seconds still load
  const lines = [`${frames} frames a second`];
  if (Number.isFinite(slowest)) lines.push(`slowest ${slowest}`);
  if ("test" in page.dataset) lines.push(`${draws} draws`, `${triangles.toLocaleString("en")} triangles`);
  get("#f3-rate").textContent = lines.join("\n"); // one under the other, clear of the bar
  Object.assign(page.dataset, { frames, draws, triangles });
}

async function measure() {
  for (;;) {
    await act(data);
    view.settle(JSON.stringify(data));
    await new Promise((next) => setTimeout(next, 1000));
  }
}

// What the view calls. Words cross as JSON text, numbers as they are.
window.fightHost = {
  ready() {
    view = window.fightView;
    view.settle(JSON.stringify(data));
    view.over(mouse.over);
    canvas.tabIndex = -1; // every place on it has a control in the bar
    unseen(data);
    get("#f3-loading").hidden = true;
    page.dataset.state = "ready";
    fit();
    if ("test" in page.dataset) return void measure();
    const tell = get("#tell[data-tell]");
    if (tell && firstTry(tell)) told(post(tell, data));
  },
  point(text) { pointed = text ? JSON.parse(text) : null; tip(); },
  press(text) { press(JSON.parse(text)); },
  act: doing,
  shot,
  landed(text) { landed(JSON.parse(text)); },
  done() { acted?.(); },
  rate(text) { rate(JSON.parse(text)); },
};

function begin() {
  if (stage && !data.map) return leave();
  if (!data.map) {
    get("#f3-loading").hidden = true;
    page.dataset.state = "over";
    return;
  }
  const build = page.dataset.build;
  if (!build || !document.createElement("canvas").getContext("webgl2")) return cannot();
  canvas.addEventListener("webglcontextlost", cannot);
  const script = document.createElement("script");
  script.src = `${build}.js`;
  script.addEventListener("error", cannot);
  script.addEventListener("load", async () => {
    const engine = new window.Engine({
      canvas,
      executable: build,
      mainPack: `${build}.pck`,
      canvasResizePolicy: 2, // as large as the window
      focusCanvas: false,
      args: ["--audio-driver", "Dummy"],
    });
    const progress = get("#f3-progress");
    const onProgress = (done, all) => { if (all) progress.value = done / all; };
    // The finished place this fight stands in, for place.gd. Without it the board is drawn plain.
    if (data.model) await engine.preloadFile(data.model, "/place.zip").catch(() => {});
    engine.startGame({ onProgress }).catch(cannot);
  });
  document.head.append(script);
}
if (small.matches) shut(page);
begin();
