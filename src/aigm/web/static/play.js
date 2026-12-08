const forms = document.querySelectorAll("form[data-turn]");
const action = document.querySelector("#action");
const desktop = window.matchMedia("(hover: hover) and (pointer: fine)");

action?.addEventListener("keydown", (event) => {
  if (desktop.matches && event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!action.form.querySelector('button[type="submit"]').disabled) action.form.requestSubmit();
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
    const thinking = form.querySelector(".thinking") ?? document.querySelector("#thinking");
    if (thinking) thinking.textContent = "Thinking…";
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
