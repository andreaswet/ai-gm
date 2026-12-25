// Character creator: search and family tabs filter the option cards (#223, #470).
(() => {
  // Each step on a page (a panel can hold several) filters only its own cards.
  for (const block of document.querySelectorAll("[data-step]")) {
    const items = [...block.querySelectorAll(".option-grid li")];
    const groups = [...block.querySelectorAll(".option-group")];
    const search = block.querySelector("[data-filter]");
    const chips = [...block.querySelectorAll(".chip")];
    let family = "";
    const apply = () => {
      const text = (search?.value || "").toLowerCase();
      for (const li of items) {
        li.hidden = !("always" in li.dataset) && (!li.dataset.text.includes(text) || (family !== "" && li.dataset.family !== family));
      }
      for (const group of groups) {
        group.hidden = !group.querySelector("li:not([hidden])");
        if (text && !group.hidden && group.tagName === "DETAILS") group.open = true; // show what a search finds
      }
    };
    search?.addEventListener("input", apply);
    for (const chip of chips) {
      chip.addEventListener("click", () => {
        family = chip.dataset.family;
        for (const c of chips) c.setAttribute("aria-pressed", c === chip ? "true" : "false");
        apply();
      });
    }
  }
  // A picture that fails to load gives way to the option's initial.
  for (const img of document.querySelectorAll("[data-picture]")) {
    const drop = () => (img.closest(".card-picture, .portrait-frame") || img).remove();
    if (img.complete && img.naturalWidth === 0) drop();
    else img.addEventListener("error", drop);
  }
  // Looking at an option reloads the page: keep the list where the player left it.
  const list = document.querySelector("[data-keep-scroll]");
  const key = `creator-scroll:${location.pathname}:${list?.dataset.keepScroll}`;
  try {
    if (list) list.scrollTop = Number(sessionStorage.getItem(key)) || 0;
    list?.addEventListener("scroll", () => sessionStorage.setItem(key, list.scrollTop), { passive: true });
  } catch {
    // Storage can be blocked; the list then starts at the top.
  }
})();
// Start over asks once before it clears every pick (D-174).
for (const button of document.querySelectorAll("[data-confirm]")) {
  button.addEventListener("click", (event) => {
    if (!window.confirm(button.dataset.confirm)) event.preventDefault();
  });
}
document.querySelector('.creator-steps [aria-current="step"]')?.scrollIntoView({ block: "nearest", inline: "center" });
