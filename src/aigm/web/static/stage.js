// The story pane of the pirate game's play screens (D-354). It folds away and stays folded in
// this browser; the text field, the latest result and sentence and a mark for unread text stay.
const pane = document.querySelector(".pane");
const foldButton = document.querySelector("#pane-fold");
const scroller = document.querySelector(".play-scroll");
const newest = document.querySelector("#latest-turn");
const newestTurn = newest?.getAttribute("aria-label") ?? "";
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

// How the newest turn went: its die and success, or what changed without a test, such as
// cargo bought or hands hired.
function lastResult() {
  const notes = [...(newest?.querySelectorAll(".margin-note") ?? [])];
  const note = notes.reverse().find((one) => one.querySelector(".slip-box, .press-result, .item-notes"));
  if (!note) return null;
  const line = document.createElement("span");
  line.className = "last-result";
  const how = note.querySelector(".slip-box :is(.hit, .miss)");
  if (how) {
    const parts = [note.querySelector(".slip-box .die-face"), how].filter(Boolean);
    line.append(...parts.map((part) => part.cloneNode(true)));
  } else {
    const plain = (part) => part.textContent.trim().replace(/\s+/g, " ");
    const rows = [...note.querySelectorAll(".press-result, .attack-row, .item-notes li")];
    line.textContent = rows
      .map((row) => (row.matches(".attack-row") ? [...row.children].map(plain).join(" ") : plain(row)))
      .join(" · ");
  }
  return line;
}

function setFold(folded) {
  document.body.toggleAttribute("data-folded", folded);
  foldButton.setAttribute("aria-expanded", String(!folded));
  foldButton.setAttribute("aria-label", folded ? "Open the story" : "Fold the story");
  const last = document.querySelector("#pane-last");
  last.replaceChildren(...(folded ? [lastResult(), lastWords()].filter(Boolean) : []));
  last.hidden = !last.textContent;
  if (!folded) keep(readKey, newestTurn);
  pane.toggleAttribute("data-unread", folded && kept(readKey) !== newestTurn);
}

// A waiting roll or the end of the campaign opens the pane, and does not change the choice.
const needed = document.querySelector("#waiting, .play-on");
setFold(!needed && kept("pane-folded") === "1");
foldButton.addEventListener("click", () => {
  const folded = !document.body.hasAttribute("data-folded");
  keep("pane-folded", folded ? "1" : "0");
  setFold(folded);
  if (!folded) showNewest();
});

const recapOpen = document.querySelector("#recap:not([hidden])");
if (!recapOpen && ["", "#latest-turn"].includes(window.location.hash)) {
  showNewest();
  window.addEventListener("load", showNewest); // after the browser's own move to the address
}

// What the menu opens shuts the menu.
document.querySelectorAll(".settings button[aria-haspopup]").forEach((button) => {
  button.addEventListener("click", () => {
    button.closest("details").open = false;
  });
});
