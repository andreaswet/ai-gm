// On a page with a 3D fight fight3d.js sends every turn and puts the server's next page in
// place of this one, with a "placed" event, so what belongs to those parts is set up again (D-354).
const swapped = document.querySelector("#fight3d") !== null;
const forms = swapped ? [] : document.querySelectorAll("form[data-turn]");
const action = document.querySelector("#action");
const desktop = window.matchMedia("(hover: hover) and (pointer: fine)");

document.addEventListener("keydown", (event) => {
  if (event.target.id !== "action" || !desktop.matches) return;
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    const { form } = event.target;
    if (!form.querySelector('button[type="submit"]').disabled) form.requestSubmit();
  }
});

// One turn at a time: the first submit disables every turn button (a waiting roll has several).
forms.forEach((form) => {
  form.addEventListener("submit", (event) => {
    const send = form.querySelector('button[type="submit"]');
    if (send.disabled) {
      event.preventDefault();
      return;
    }
    forms.forEach((other) => {
      other.querySelector('button[type="submit"]').disabled = true;
    });
    form.closest("dialog.brings")?.close();
    const thinking = form.querySelector(".thinking") ?? document.querySelector("#thinking");
    if (thinking) thinking.textContent = form.dataset.says ?? "Thinking…";
    form.querySelector(".notice")?.setAttribute("hidden", "");
  });
});

window.addEventListener("pageshow", () => {
  forms.forEach((form) => {
    const send = form.querySelector('button[type="submit"]');
    // A button the ruleset greyed out (data-locked) stays disabled.
    send.disabled = send.hasAttribute("data-locked");
    const thinking = form.querySelector(".thinking");
    if (thinking) thinking.textContent = "";
  });
  const status = document.querySelector("#thinking");
  if (status) status.textContent = "";
});

// A line with more acts than one turn plays: asked in the middle of the screen (D-270).
// Edit goes back to the text box, with the line still in it.
function askAboutLine() {
  const askFirst = document.querySelector("#ask-first");
  if (!askFirst) return;
  askFirst.removeAttribute("open"); // shown without scripts; now as a real pop-up
  // After load: the address ends in #latest-turn, and the browser's move there takes the focus.
  const ask = () => askFirst.showModal();
  if (document.readyState === "complete") ask();
  else window.addEventListener("load", () => setTimeout(ask));
  askFirst.querySelector("form[data-turn]").addEventListener("submit", () => {
    askFirst.querySelector('[data-edit]').disabled = true;
  });
  askFirst.addEventListener("close", () => {
    window.history.replaceState(null, "", window.location.pathname); // asked once
    const line = document.querySelector("#action");
    line?.focus();
    line?.setSelectionRange(line.value.length, line.value.length);
  });
}
askAboutLine();

// A fight's round is over, or something big happened: the GM tells it, with no button to
// press (D-253). Sent in the background, so the roll card and the result can be read
// meanwhile. Sent once for each telling: after a failure or a reload the button is there.
const tell = swapped ? null : document.querySelector("#tell[data-tell]");
function tellTried() {
  const key = `${window.location.pathname} ${tell.dataset.tell}`;
  try {
    if (sessionStorage.getItem("tell-tried") === key) return true;
    sessionStorage.setItem("tell-tried", key);
    return false;
  } catch {
    return true; // no memory of it: the button, never a loop
  }
}
async function sendTell() {
  const send = tell.querySelector("button");
  const status = tell.querySelector(".thinking");
  // The lock holds for every control that plays or takes back a turn.
  const held = [
    ...document.querySelectorAll('form[data-turn] button[type="submit"], .undo-turn button, .play-on button'),
  ].filter((button) => !button.disabled);
  held.forEach((button) => {
    button.disabled = true;
  });
  send.hidden = true;
  status.textContent = tell.dataset.says;
  let answer = null;
  try {
    answer = await fetch(tell.action, { method: "POST", body: new URLSearchParams(new FormData(tell)) });
  } catch {
    answer = null;
  }
  if (answer?.ok && answer.redirected) {
    const go = () => {
      try {
        sessionStorage.removeItem("tell-tried"); // an undo brings the same turn number back
      } catch {
        // Then the next telling waits for its button.
      }
      // A new address, so the browser opens at the passage and gives it the focus.
      window.location.replace(`${window.location.pathname}?told=${tell.dataset.tell}#latest-turn`);
    };
    // Closing the roll card can open the dice panel: wait until nothing is open.
    const leave = () => {
      const open = document.querySelector("dialog[open]");
      if (open) open.addEventListener("close", () => setTimeout(leave), { once: true });
      else go();
    };
    leave();
    return;
  }
  status.textContent = "";
  tell.querySelector(".notice").hidden = false;
  held.forEach((button) => {
    button.disabled = false;
  });
  send.hidden = false;
  tell.scrollIntoView({ block: "nearest" });
}
if (tell && !tellTried()) window.addEventListener("load", () => setTimeout(sendTell));

// The Sheet shows one hero at a time when there is a party (D-157); without scripts, all show.
function showSheet(id) {
  const sheetTabs = [...document.querySelectorAll("[data-sheet]")];
  const shown = sheetTabs.some((tab) => tab.dataset.sheet === id) ? id : sheetTabs[0]?.dataset.sheet;
  sheetTabs.forEach((tab) => {
    const on = tab.dataset.sheet === shown;
    tab.setAttribute("aria-pressed", String(on));
    document.getElementById(`sheet-${tab.dataset.sheet}`).hidden = !on;
  });
}
document.addEventListener("click", (event) => {
  const tab = event.target.closest("[data-sheet]");
  if (tab) showSheet(tab.dataset.sheet);
});
// Each hero's sheet shows one part at a time behind tabs (D-168). The open tab is kept for the
// browser tab's session, by name, so it stays put across turns and heroes.
const partKey = "aigm-sheet-part";
let openPart = null; // kept here too, for a browser that refuses storage
function savedPart() {
  try {
    return sessionStorage.getItem(partKey) ?? openPart;
  } catch {
    return openPart;
  }
}
function showPart(list, name) {
  const tabs = [...list.querySelectorAll("[role=tab]")];
  const pick = tabs.find((t) => t.dataset.tab === name) || tabs[0];
  tabs.forEach((t) => {
    const on = t === pick;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
  });
  return pick;
}
const setUpTabs = () => document.querySelectorAll(".sheet-tabs").forEach((list) => {
  list.hidden = false;
  list.closest(".sheet").classList.add("tabbed");
  showPart(list, savedPart());
  list.addEventListener("click", (event) => {
    const tab = event.target.closest("[role=tab]");
    if (!tab) return;
    openPart = tab.dataset.tab;
    try {
      sessionStorage.setItem(partKey, openPart);
    } catch {
      // storage refused: the tab is kept only until the page reloads
    }
    document.querySelectorAll(".sheet-tabs").forEach((l) => showPart(l, tab.dataset.tab));
  });
  list.addEventListener("keydown", (event) => {
    const tabs = [...list.querySelectorAll("[role=tab]")];
    const at = tabs.indexOf(document.activeElement);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (at < 0 || to === undefined) return;
    event.preventDefault();
    const next = tabs[(to + tabs.length) % tabs.length];
    next.focus();
    next.click();
  });
});
setUpTabs();
showSheet("");
// The Sheet tab opens the sheet drawer here, on the hero picked to act (D-175).
function openSheet() {
  const sheet = document.querySelector("#character-sheet");
  if (!sheet) return;
  showSheet(document.querySelector("#actor")?.value || "");
  sheet.showModal();
}
document.addEventListener("click", (event) => {
  if (!event.target.closest("[data-open-sheet]") || !document.querySelector("#character-sheet")) return;
  event.preventDefault();
  openSheet();
});
if (window.location.hash === "#sheet") {
  history.replaceState(null, "", window.location.pathname + window.location.search);
  openSheet();
}

document.querySelector("#open-abilities")?.addEventListener("click", () => {
  document.querySelector("#abilities").showModal();
});
document.querySelector("#open-orders")?.addEventListener("click", () => {
  document.querySelector("#orders").showModal();
});
document.querySelector("#open-rest")?.addEventListener("click", () => {
  document.querySelector("#rest").showModal();
});
document.querySelector("#open-plot")?.addEventListener("click", (event) => {
  event.target.closest("details").open = false;
  document.querySelector("#plot").showModal();
});
// The button that opened it is in the closed menu, so the focus goes to the cogwheel.
document.querySelector("#plot")?.addEventListener("close", () => {
  document.querySelector(".settings summary").focus();
});
// Help and the tour (D-281). The tour shows itself once in each browser, before the first turn.
const help = document.querySelector("#help");
if (help) {
  const tour = help.querySelector("#tour");
  let steps = []; // each line of the tour and the part of the page it is about
  const offer = document.querySelector("#first-visit");
  let at = 0;
  const seen = () => {
    if (offer) offer.hidden = true;
    try {
      localStorage.setItem("tour-seen", "1");
    } catch {
      // The offer comes back until the first turn is played.
    }
  };
  const step = (to) => {
    at = to;
    steps.forEach(([line, part], n) => {
      line.hidden = n !== at;
      part.classList.toggle("tour-here", n === at);
    });
    tour.querySelector("#tour-count").textContent = `${at + 1} of ${steps.length}`;
    tour.querySelector("#tour-back").hidden = at === 0;
    tour.querySelector("#tour-next").textContent = at === steps.length - 1 ? "Done" : "Next";
  };
  const show = (touring) => {
    help.classList.toggle("touring", touring);
    help.querySelector("#help-heading").textContent = touring ? "Tour" : "Help";
    help.querySelector("#help-answers").hidden = touring;
    tour.hidden = !touring;
    if (!help.open) help.showModal();
    if (touring) {
      steps = [...tour.querySelectorAll("[data-part]")].map((line) => {
        line.hidden = true;
        return [line, document.querySelector(line.dataset.part)];
      }).filter(([, part]) => part?.checkVisibility({ visibilityProperty: true }));
      step(0);
      tour.querySelector("#tour-next").focus();
    }
  };
  document.querySelector("#open-help").addEventListener("click", (event) => {
    event.target.closest("details").open = false;
    show(false);
  });
  document.querySelectorAll("[data-tour]").forEach((button) => {
    button.addEventListener("click", () => {
      seen();
      show(true);
    });
  });
  tour.querySelector("#tour-back").addEventListener("click", () => {
    step(at - 1);
    if (at === 0) tour.querySelector("#tour-next").focus();
  });
  tour.querySelector("#tour-next").addEventListener("click", () => {
    if (at === steps.length - 1) help.close();
    else step(at + 1);
  });
  help.addEventListener("close", () => {
    steps.forEach(([, part]) => part.classList.remove("tour-here"));
    document.querySelector(".settings summary").focus();
  });
  if (offer) {
    offer.querySelector("#skip-tour").addEventListener("click", seen);
    try {
      offer.hidden = localStorage.getItem("tour-seen") !== null;
    } catch {
      offer.hidden = false;
    }
  }
}
// A rules word on the sheet says what it means in the line under the boxes; again shuts it.
document.addEventListener("click", (event) => {
  const word = event.target.closest?.(".term");
  if (!word) return;
  const open = word.getAttribute("aria-expanded") === "true";
  const line = document.getElementById(word.getAttribute("aria-controls"));
  for (const other of document.querySelectorAll(`.term[aria-controls="${line.id}"]`)) {
    other.setAttribute("aria-expanded", "false");
  }
  word.setAttribute("aria-expanded", String(!open));
  line.textContent = open ? "" : word.dataset.means;
});
document.querySelector("#open-data")?.addEventListener("click", () => {
  document.querySelector("#diagnostics").showModal();
});
document.querySelector("#open-jobs")?.addEventListener("click", () => {
  document.querySelector("#jobs").showModal();
  showNews();
});

// New jobs and rumors (issue #658): a count on the Jobs button until Jobs is opened.
// What was seen is kept per campaign in this browser. A campaign's first visit marks
// everything seen, so the count starts with the next new item.
const newsTools = document.querySelector("[data-news-key]");
const newsItems = [...document.querySelectorAll("#jobs [data-news]")];
const newsKeys = newsItems.map((item) => item.dataset.news);
const newsStore = newsTools && `seen-news:${newsTools.dataset.newsKey}`;
let fresh = [];
function rememberNews() {
  try {
    localStorage.setItem(newsStore, JSON.stringify(newsKeys));
  } catch {
    // Private browsing can refuse storage: the count then shows again next load.
  }
}
if (newsTools) {
  let seen = null;
  try {
    seen = JSON.parse(localStorage.getItem(newsStore));
  } catch {
    seen = null;
  }
  if (Array.isArray(seen)) {
    fresh = newsItems.filter((item) => !seen.includes(item.dataset.news));
  } else {
    rememberNews();
  }
}
const newsBadge = document.querySelector("#jobs-news");
if (fresh.length && newsBadge) {
  const count = fresh.length > 9 ? "9+" : String(fresh.length);
  newsBadge.textContent = count;
  newsBadge.hidden = false;
  document.querySelector("#open-jobs").setAttribute("aria-label", `Jobs, ${count} new`);
  document.querySelector("#jobs-news-status").textContent = `${count} new in Jobs`;
}

// Opening Jobs marks the new items in it and clears the count.
function showNews() {
  if (!fresh.length) return;
  fresh.forEach((item) => {
    item.querySelector("[data-news-tag]").hidden = false;
  });
  fresh[0].scrollIntoView({ block: "nearest" });
  fresh = [];
  newsBadge.hidden = true;
  document.querySelector("#open-jobs").removeAttribute("aria-label");
  document.querySelector("#jobs-news-status").textContent = "";
  rememberNews();
}

// Pinning a job comes back to the Jobs drawer (issue #585).
if (window.location.hash === "#jobs" && document.querySelector("#open-jobs")) {
  history.replaceState(null, "", window.location.pathname + window.location.search);
  document.querySelector("#open-jobs").click();
}

// Safari can shrink or pan only the visual viewport when the keyboard opens.
const viewport = window.visualViewport;
function fitViewport() {
  const style = document.body.style;
  if (viewport.scale === 1) {
    style.setProperty("--viewport-height", `${viewport.height}px`);
    style.setProperty("--viewport-top", `${viewport.offsetTop}px`);
  } else {
    style.removeProperty("--viewport-height");
    style.removeProperty("--viewport-top");
  }
}

if (viewport) {
  viewport.addEventListener("resize", fitViewport);
  viewport.addEventListener("scroll", fitViewport);
  fitViewport();
}

// "Last time": the story so far after a break of six hours or more (#868, D-224). The
// card stays through a reload until a turn is played; seen is kept as the player leaves.
// Visits are kept for every campaign page, also before the first story so far exists, so
// the first recap waits for a real break; a tab come back to after a break shows it too.
const recap = document.querySelector("#recap");
const recapKey = document.querySelector("[data-recap-key]")?.dataset.recapKey;
const RECAP_BREAK = 6 * 60 * 60 * 1000;
function recapMemory() {
  try {
    return JSON.parse(localStorage.getItem(`recap:${recapKey}`)) || {};
  } catch {
    return {};
  }
}
function rememberRecap(memory) {
  try {
    localStorage.setItem(`recap:${recapKey}`, JSON.stringify(memory));
  } catch {
    // Private browsing can refuse storage: the card then shows only after a fresh load.
  }
}
function recapDue(memory) {
  const turn = recap ? Number(recap.dataset.recapTurn) : null;
  const away = !memory.seen || Date.now() - memory.seen > RECAP_BREAK;
  return Boolean(recap) && (memory.open === turn || away);
}
let recapShown = false;
if (recapKey) {
  recapShown = recapDue(recapMemory());
  if (recap) recap.hidden = !recapShown;
  const open = recapShown ? Number(recap.dataset.recapTurn) : null;
  rememberRecap({ seen: Date.now(), open });
  const leave = () => rememberRecap({ ...recapMemory(), seen: Date.now() });
  window.addEventListener("pagehide", leave);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      leave();
    } else if (recap && recap.hidden && recapDue({ ...recapMemory(), open: null })) {
      recap.hidden = false;
      rememberRecap({ seen: Date.now(), open: Number(recap.dataset.recapTurn) });
      recap.scrollIntoView({ block: "start" });
    }
  });
}
if (recap) {
  document.querySelector("#recap-close").addEventListener("click", () => {
    recap.hidden = true;
    rememberRecap({ seen: Date.now(), open: null });
    document.querySelector("#latest-turn")?.focus();
  });
}

const latest = document.querySelector("#latest-turn");
// The list a press in the drawer was picked from, kept for the page that comes back.
const pickKey = `pick ${window.location.pathname}`;
document.querySelectorAll("#rest details.fight-pick").forEach((pick) => {
  pick.addEventListener("submit", (event) => {
    const pressed = event.target.querySelector('input[name="button"]')?.value;
    try {
      if (pressed) sessionStorage.setItem(pickKey, pressed);
    } catch {
      // no memory of it: the list comes back folded
    }
  });
});
let picked = null; // forgotten on every page, so an old one never opens by itself
try {
  picked = sessionStorage.getItem(pickKey);
  sessionStorage.removeItem(pickKey);
} catch {
  // no memory of it: the list stays folded
}
function reopenPick(drawer) {
  const inputs = [...drawer.querySelectorAll('details.fight-pick input[name="button"]')];
  const same = inputs.find((input) => input.value === picked);
  if (same) same.closest("details").open = true;
}
// Business settled in the Port drawer comes back to it, with what it did read out first; the
// story behind stands at that turn (D-294). A captured ship's card is still there, so there the focus
// is on the turn, whose strip lands at the foot of the story (D-305).
const settled = window.location.hash === "#rest";
if (settled) {
  history.replaceState(null, "", window.location.pathname + window.location.search);
  const drawer = document.querySelector("#rest");
  const done = drawer?.querySelector("#done");
  if (done) {
    drawer.showModal();
    reopenPick(drawer); // one press often follows another there, such as slot by slot (D-355)
    done.focus();
    drawer.addEventListener("close", () => latest?.focus(), { once: true });
  } else {
    latest?.focus({ preventScroll: true });
  }
}
if (recapShown && (!window.location.hash || window.location.hash === "#latest-turn")) {
  recap.scrollIntoView({ block: "start" });
} else if (window.location.hash === "#fight-board" && document.querySelector("#fight-board")) {
  // A move by button that leaves the hero to act: the board is the result (D-244).
  const board = document.querySelector("#fight-board");
  board.focus({ preventScroll: true });
  board.scrollIntoView({ block: "start" });
  board.querySelector(".b-current")?.closest(".board-scroll").scrollIntoView({ block: "nearest" });
} else if (latest && (!window.location.hash || window.location.hash === "#latest-turn")) {
  latest.scrollIntoView({ block: settled ? "end" : "start" });
}

// Wide screens show the fight panel's order beside the story, so its fold must be open there.
const wide = window.matchMedia("(min-width: 80rem)");
function openOnWide() {
  if (!wide.matches) return;
  document.querySelectorAll(".fight-panel, [data-wide-open]").forEach((fold) => {
    fold.open = true;
  });
}
wide.addEventListener("change", openOnWide);
openOnWide();

// The fight order is one line that scrolls sideways: keep whoever acts now in view.
const actingNow = document.querySelector(".fight-strip .is-actor");
if (actingNow) {
  const strip = actingNow.parentElement;
  strip.scrollLeft = Math.max(0, actingNow.offsetLeft - strip.offsetLeft - 8);
}

// A large fight board scrolls inside its frame: start with whoever acts now in the middle, on
// every floor. The column letters and row numbers stay in view.
const setUpBoards = () => document.querySelectorAll(".board-scroll").forEach((frame) => {
  const picture = frame.querySelector("svg");
  const label = frame.dataset.label ?? "Fight board, scrolls";
  const [columns, rows, corner] = ["cols", "rows", "corner"].map((part) => frame.querySelector(`.b-${part}`));
  frame.addEventListener("scroll", () => {
    if (!columns) return;
    const scale = picture.viewBox.baseVal.width / picture.getBoundingClientRect().width;
    const [left, top] = [frame.scrollLeft * scale, frame.scrollTop * scale];
    columns.setAttribute("transform", `translate(0 ${top})`);
    rows.setAttribute("transform", `translate(${left} 0)`);
    corner.setAttribute("transform", `translate(${left} ${top})`);
    columns.classList.toggle("is-moved", frame.scrollTop > 0);
    rows.classList.toggle("is-moved", frame.scrollLeft > 0);
    corner.classList.toggle("is-moved", left > 0 || top > 0);
  });
  function centre() {
    if (frame.scrollWidth <= frame.clientWidth && frame.scrollHeight <= frame.clientHeight) return;
    frame.tabIndex = 0; // the arrow keys can move it
    frame.setAttribute("role", "group");
    frame.setAttribute("aria-label", label);
    const actor = frame.querySelector(".b-focus") ?? frame.querySelector(".b-party");
    if (!actor) return;
    const box = frame.getBoundingClientRect();
    const spot = actor.getBoundingClientRect();
    frame.scrollLeft += spot.left + spot.width / 2 - box.left - box.width / 2;
    frame.scrollTop += spot.top + spot.height / 2 - box.top - box.height / 2;
  }
  centre();
  // A folded floor has no size until it is opened for the first time.
  const fold = frame.closest(".board-floor:not([open])");
  fold?.addEventListener("toggle", centre, { once: true });
});
setUpBoards();
document.addEventListener("placed", () => {
  askAboutLine();
  setUpTabs();
  showSheet("");
  setUpBoards();
});

// After each result a phone shows the story first: the fight panel starts folded to its one
// summary line, and the player opens it for the buttons (#451).
if (window.matchMedia("(max-width: 43rem)").matches) {
  document.querySelectorAll(".fight-panel").forEach((fold) => {
    fold.open = false;
  });
}

// Leave it (issue #569): only closes the find's card; nothing changes, so no turn is spent.
document.querySelectorAll("[data-leave]").forEach((button) => {
  button.addEventListener("click", () => {
    const card = button.closest("details");
    if (!card) return;
    card.open = false;
    card.querySelector("summary").focus();
  });
});

// The dice panel (D-065): a button opens it, at a turn's first roll when it names one.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-dice-turn]");
  if (!button) return;
  const dicePanel = document.querySelector("#dice-panel");
  dicePanel.showModal();
  const id = button.dataset.diceTurn;
  const turn = id && dicePanel.querySelector(`#dice-turn-${id}`);
  if (!turn) return;
  const cards = turn.querySelectorAll(".roll-card");
  const card = cards[Number(button.dataset.diceCard || 0)] ?? cards[0];
  if (card) card.open = true;
  turn.scrollIntoView({ block: "start" });
  (card?.querySelector("summary") ?? turn).focus?.();
});

// Tapping a hero's portrait picks who acts this turn; tapping them again goes back to whoever
// the words name. The pick is the composer's actor field; the page may start with one.
const actor = document.querySelector("#actor");
const firstActor = actor?.value;
const actsNote = document.querySelector("#acts-note");
const actsHint = actsNote?.textContent;
const picks = [...document.querySelectorAll("[data-acts]")];
function pickActor(id) {
  actor.value = id;
  let picked = null;
  picks.forEach((pick) => {
    pick.setAttribute("aria-pressed", String(pick.dataset.acts === id));
    if (pick.dataset.acts === id) picked = pick;
  });
  if (actsNote) actsNote.textContent = picked ? picked.getAttribute("aria-label") : actsHint;
}
picks.forEach((pick) => {
  pick.addEventListener("click", () => pickActor(actor.value === pick.dataset.acts ? "" : pick.dataset.acts));
});
window.addEventListener("pageshow", () => {
  if (actor) pickActor(firstActor);
});

// The way to the 3D fight shows where the browser can draw it (D-259).
const in3d = document.querySelector("[data-needs-3d]");
if (in3d && document.createElement("canvas").getContext("webgl2")) in3d.hidden = false;
