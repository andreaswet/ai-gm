// The story pane of the pirate game's play screens (D-354). It folds away and stays folded in
// this browser; the text field, the latest result and sentence and a mark for unread text stay.
let pane, scroller, newest, newestTurn; // of the page as it stands now
const readKey = `pane-read:${window.location.pathname}`;

function kept(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage refused: the pane opens on every page
  }
}
function keep(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Kept until the page reloads.
  }
}

// The newest turn at the foot of the pane when the one before it fits in whole too, else from
// its first line.
function showNewest() {
  if (!newest) return;
  const before = [...scroller.querySelectorAll(".turn")].at(-2) ?? newest;
  const fits = scroller.scrollHeight - before.offsetTop <= scroller.clientHeight;
  scroller.scrollTop = fits ? scroller.scrollHeight : newest.offsetTop - 12;
}

// The last sentence of the story, or the last two when it is only a few words.
function lastWords() {
  const text = [...(newest ?? scroller).querySelectorAll(".prose:not(blockquote), .dialogue p")].at(-1);
  const sentences = text?.textContent.trim().match(/[^.!?…]+[.!?…]+["”’)]*\s*/g) ?? [];
  const last = sentences.at(-1) ?? text?.textContent ?? "";
  return (last.length < 40 ? sentences.slice(-2).join("") || last : last).trim();
}

const plain = (part) => part.textContent.trim().replace(/\s+/g, " ");

// A line for each hero hit and one for all that missed, so that a round of many foes stays short.
function harm(blows) {
  const missed = blows.filter((row) => row.querySelector(".miss ~ span"));  // not a failed skill
  const hurt = new Map();
  for (const row of blows.filter((one) => !missed.includes(one))) {
    const key = plain(row.children[0]).split(" → ")[1] ?? row;
    hurt.set(key, [...(hurt.get(key) ?? []), row]);
  }
  const lines = [...hurt].map(([target, rows]) => {
    const [who, how] = rows[0].children;
    if (rows.length < 2) return `${plain(who)}: ${plain(how.querySelector(".hit ~ span") ?? how)}`;
    const damage = rows.reduce((sum, row) => sum + parseInt(row.querySelector(".hit ~ span").textContent), 0);
    return `${target}: ${damage} damage from ${rows.length} attacks`;
  });
  if (missed.length === 1) lines.push(`${plain(missed[0].children[0])}: miss`);
  if (missed.length > 1) lines.push(`${missed.length} attacks miss`);
  return lines;
}

// How the newest turn went: its die and success, what the foes did to each hero and how many
// missed, or what changed without a test, such as cargo bought or hands hired.
function lastResult() {
  const notes = [...(newest?.querySelectorAll(".margin-note") ?? [])];
  const note = notes.reverse().find((one) => one.querySelector(".slip-box, .press-result, .item-notes"));
  if (!note) return null;
  const line = document.createElement("span");
  line.className = "last-result";
  const how = note.querySelector(".slip-box :is(.press-result, .roll-test .hit, .roll-test .miss)");
  const blows = [...note.querySelectorAll(".attack-row")];
  const die = (how || blows.length === 1) && note.querySelector(".slip-box .die-face");
  if (die) line.append(die.cloneNode(true));
  if (how) line.append(how.cloneNode(true));
  const other = how ? [] : [...note.querySelectorAll(".press-result, .item-notes li")].map(plain);
  const rows = document.createElement("span");
  rows.textContent = (blows.length ? harm(blows) : other).join("\n");
  if (rows.textContent) line.append(rows);
  return line;
}

function setFold(folded) {
  document.body.toggleAttribute("data-folded", folded);
  const foldButton = document.querySelector("#pane-fold");
  foldButton.setAttribute("aria-expanded", String(!folded));
  foldButton.setAttribute("aria-label", folded ? "Open the story" : "Fold the story");
  const last = document.querySelector("#pane-last");
  last.replaceChildren(...(folded ? [lastResult(), lastWords()].filter(Boolean) : []));
  last.hidden = !last.textContent;
  if (!folded) keep(readKey, newestTurn);
  pane.toggleAttribute("data-unread", folded && kept(readKey) !== newestTurn);
}

// Set up the pane. A waiting roll or the end of the campaign opens it, and does not change
// the choice.
function setUpPane() {
  pane = document.querySelector(".pane");
  scroller = document.querySelector(".play-scroll");
  newest = document.querySelector("#latest-turn");
  newestTurn = newest?.getAttribute("aria-label") ?? "";
  const needed = document.querySelector("#waiting, .play-on");
  setFold(!needed && kept("pane-folded") === "1");
}
setUpPane();
document.addEventListener("click", (event) => {
  if (!event.target.closest("#pane-fold")) return;
  const folded = !document.body.hasAttribute("data-folded");
  keep("pane-folded", folded ? "1" : "0");
  setFold(folded);
  if (!folded) showNewest();
  window.dispatchEvent(new Event("resize")); // a 3D fight behind it takes the new room
});

const recapOpen = document.querySelector("#recap:not([hidden])");
if (!recapOpen && ["", "#latest-turn"].includes(window.location.hash)) {
  showNewest();
  window.addEventListener("load", showNewest); // after the browser's own move to the address
}
// fight3d.js has put the page after a press in place (D-354).
document.addEventListener("placed", () => {
  setUpPane();
  showNewest();
});

// What the menu opens shuts the menu.
document.querySelectorAll(".settings button[aria-haspopup]").forEach((button) => {
  button.addEventListener("click", () => {
    button.closest("details").open = false;
  });
});

// -- the action bar of a land fight, with a board or without ------------------------------------

const narrow = window.matchMedia("(max-width: 63.99rem)"); // stage.css then places what opens

function disarm() {
  for (const plate of document.querySelectorAll(".act-plate.armed")) plate.classList.remove("armed");
}

let finger = false; // whether a finger or a mouse was used last
document.addEventListener("pointerdown", (event) => {
  finger = event.pointerType === "touch";
  if (!event.target.closest(".act-plate")) disarm();
});
document.addEventListener("click", (event) => {
  const picture = event.target.closest(".act-plate");
  if (!picture) return;
  for (const other of document.querySelectorAll(".f3-pick[open]")) { // one open at a time
    if (!other.contains(picture)) other.open = false;
  }
  // A finger can't point: its first tap on a picture says what it does, and the second does it.
  const again = picture.matches('.armed[type="submit"]');
  disarm();
  if (!finger || again || picture.localName !== "button" || picture.hasAttribute("aria-haspopup")) return;
  event.preventDefault();
  picture.classList.add("armed");
});

// What opens, and the line of a picture pointed at, stand over the middle of the bar, and a name
// under its place in the turn order: clear of the world's edges and the party.
function clear(box) {
  box.style.translate = "";
  if (narrow.matches) return;
  const at = box.getBoundingClientRect();
  const world = document.querySelector(".world").getBoundingClientRect();
  const party = document.querySelector(".party-row").getBoundingClientRect();
  const across = Math.max(world.left + 8 - at.left, Math.min(0, world.right - 8 - at.right));
  const up = at.left + across < party.right ? Math.max(0, at.bottom + 8 - party.top) : 0;
  box.style.translate = `calc(-50% + ${across}px) ${-up}px`;
}
document.addEventListener("toggle", (event) => {
  if (event.target.matches(".action-bar .f3-pick[open]")) clear(event.target.querySelector(".f3-sheet"));
}, true);
for (const kind of ["pointerover", "focusin"]) {
  document.addEventListener(kind, (event) => {
    const at = event.target.closest?.(".act-plate, .dial, .turn-order li");
    const line = at?.querySelector(".plate-line, .edge-name");
    if (line) clear(line);
    // A finger's tap, or a screen too narrow for labels: what they say stands below the strip.
    const name = event.target.closest?.(".turn-order li, .party-ship")?.querySelector(".edge-name");
    document.querySelector(".edge-told")?.replaceChildren(...(name?.cloneNode(true).childNodes ?? []));
  });
}

// -- the water of a sea fight -------------------------------------------------------------------

const water = document.querySelector(".sea-svg");
const spot = (ship) => ship.dataset.at.split(" ").map(Number);
const framed = water?.getAttribute("viewBox").split(" ").map(Number);

// The picture keeps clear of the party and the bar however high they stand, and of the folded
// story's last lines: above them or beside them, where the ships come out larger. The ships'
// letters stay as large as the page's other words.
function fit() {
  const sea = water.parentElement.getBoundingClientRect();
  const lines = document.querySelector("#pane-last").getBoundingClientRect();
  let foot = document.querySelector(".world-foot").offsetHeight;
  let side = 0;
  if (lines.height && lines.left < sea.right) {
    const [below, beside] = [sea.bottom - lines.top, sea.right - lines.left];
    const size = (wide, high) => Math.min(wide / framed[2], high / framed[3]);
    const above = Math.max(foot, below);
    if (size(sea.width, sea.height - above) < size(sea.width - beside, sea.height - foot)) side = beside;
    else foot = above;
  }
  const world = water.closest(".world");
  world.style.setProperty("--foot", `${foot}px`);
  world.style.setProperty("--side", `${side}px`);
  world.style.setProperty("--note", `${document.querySelector(".sea-note")?.offsetHeight ?? 0}px`);
  water.style.setProperty("--pixel", 1 / water.getScreenCTM().a);
}

// A line from the party's ship to the one that a press pointed at is aimed at.
function aim(event) {
  const from = ".action-bar form[data-option]";
  const form = event.target.closest?.(from) ?? document.activeElement?.closest(from);
  const to = form && water.querySelector(`[data-ship="${CSS.escape(form.dataset.option)}"]`);
  const line = water.querySelector(".s-aim");
  for (const ship of water.querySelectorAll(".aimed")) ship.classList.toggle("aimed", ship === to);
  to?.classList.add("aimed");
  line.toggleAttribute("hidden", !to);
  if (!to) return;
  const [[ax, ay], [bx, by]] = [water.querySelector(".ours"), to].map(spot);
  const far = Math.hypot(bx - ax, by - ay);
  const [x, y] = [(bx - ax) / far, (by - ay) / far];
  const over = (ay + by) / 2 - far * 0.2; // high above the water, as a ball flies
  const ends = `${ax + x * 14} ${ay + y * 10}Q${(ax + bx) / 2} ${over}`;
  for (const path of line.children) path.setAttribute("d", `M${ends} ${bx - x * 14} ${by - y * 10}`);
}

// The ships sail from where the last page showed them to where they lie now.
function sail() {
  const key = `ships:${window.location.pathname}`;
  const ships = [...water.querySelectorAll(".ship")];
  const turn = Number(water.parentElement.dataset.round);
  const before = JSON.parse(kept(key) ?? "null");
  keep(key, JSON.stringify({ turn, frame: framed, at: Object.fromEntries(ships.map((s) => [s.dataset.ship, spot(s)])) }));
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (still || !before || turn <= before.turn || turn > before.turn + 2) return;
  const start = performance.now();
  const step = (time) => {
    const part = Math.min(1, Math.max(0, time - start) / 1100);
    const left = (1 - part) ** 3; // of the way, slower towards the end
    const at = (from, to) => to + (from - to) * left;
    water.setAttribute("viewBox", framed.map((to, n) => at(before.frame[n], to)).join(" "));
    for (const ship of ships) {
      const [x, y, turned] = spot(ship);
      const [oldX, oldY, old] = before.at[ship.dataset.ship] ?? [x, y, turned];
      const short = turned + ((old - turned + 540) % 360) - 180; // round the short way
      ship.setAttribute("transform", `translate(${at(oldX, x)} ${at(oldY, y)})`);
      const now = at(short, turned);
      for (const part of ship.querySelectorAll(".s-turn")) part.setAttribute("transform", `rotate(${now})`);
      const picture = ship.querySelector("image"); // there is one for each of the six headings
      const heading = (Math.round(now / 60) + 6) % 6;
      picture?.setAttribute("href", picture.getAttribute("href").replace(/\d(?=\.webp)/, heading));
    }
    fit();
    if (part < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
if (water) {
  const watch = new ResizeObserver(fit);
  for (const one of [water.parentElement, ...document.querySelectorAll(".world-foot, #pane-last")]) watch.observe(one);
  fit();
  document.addEventListener("pointerover", aim);
  document.addEventListener("focusin", aim);
  sail();
}

// A number presses the picture that shows it, and Escape shuts what is open.
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (document.querySelector("dialog[open], #fight3d.busy")) return;
  if (event.key === "Escape") {
    const open = [...document.querySelectorAll(".f3-pick[open]")].at(-1); // the innermost
    if (!open) return;
    open.open = false;
    open.querySelector("summary").focus();
  } else if (/^[1-9]$/.test(event.key) && !event.target.matches("input, textarea, select")) {
    const picture = document.querySelectorAll(".plates .act-plate")[event.key - 1];
    picture?.focus(); // the next Tab goes on from there, and one that can't be used says why
    picture?.click();
  }
});
