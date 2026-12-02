const form = document.querySelector("#composer");
const action = document.querySelector("#action");
const send = form.querySelector('button[type="submit"]');
const status = document.querySelector("#thinking");
const desktop = window.matchMedia("(hover: hover) and (pointer: fine)");

action.addEventListener("keydown", (event) => {
  if (desktop.matches && event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) form.requestSubmit();
  }
});

form.addEventListener("submit", (event) => {
  if (send.disabled) {
    event.preventDefault();
    return;
  }
  send.disabled = true;
  status.textContent = "Thinking…";
});

window.addEventListener("pageshow", () => {
  send.disabled = false;
  status.textContent = "";
});

document.querySelector("#open-sheet")?.addEventListener("click", () => {
  document.querySelector("#character-sheet").showModal();
});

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

const latest = document.querySelector("#latest-turn");
if (latest && (!window.location.hash || window.location.hash === "#latest-turn")) {
  latest.scrollIntoView({ block: "start" });
}
