// A button with data-opens shows the dialog of that id (a person's profile).
document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-opens]");
  if (opener) document.getElementById(opener.dataset.opens)?.showModal();
});

// Faded words in the player's own line say why they were not played (D-270).
function whySkipped(event) {
  const words = event.target.closest?.(".skipped");
  if (!words) return;
  event.preventDefault();
  const why = document.getElementById(words.getAttribute("aria-controls"));
  why.hidden = !why.hidden;
  for (const each of document.querySelectorAll(`.skipped[aria-controls="${why.id}"]`)) {
    each.setAttribute("aria-expanded", String(!why.hidden));
  }
}
document.addEventListener("click", whySkipped);
document.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") whySkipped(event);
});

// Page changes animate only into the play page, where a fight opens or closes (D-200).
// A change cut short by a fast click is not an error.
function quiet(change) {
  for (const step of [change?.ready, change?.finished, change?.updateCallbackDone]) {
    step?.catch(() => {});
  }
}
window.addEventListener("pageswap", (event) => quiet(event.viewTransition));
window.addEventListener("pagereveal", (event) => {
  quiet(event.viewTransition);
  if (event.viewTransition && !document.body?.classList.contains("web-play")) {
    try {
      event.viewTransition.skipTransition();
    } catch {
      // Already finished.
    }
  }
});
window.addEventListener("unhandledrejection", (event) => {
  if (event.reason?.name === "InvalidStateError" && /[Tt]ransition/.test(event.reason.message)) {
    event.preventDefault();
  }
});
