// Character creator: search and family tabs filter the option cards (#223, #470).
(() => {
  const items = [...document.querySelectorAll(".option-grid li")];
  const groups = [...document.querySelectorAll(".option-group")];
  const search = document.querySelector("[data-filter]");
  const chips = [...document.querySelectorAll(".chip")];
  let family = "";
  const apply = () => {
    const text = (search?.value || "").toLowerCase();
    for (const li of items) {
      li.hidden = !li.dataset.text.includes(text) || (family !== "" && li.dataset.family !== family);
    }
    for (const group of groups) group.hidden = !group.querySelector("li:not([hidden])");
  };
  search?.addEventListener("input", apply);
  for (const chip of chips) {
    chip.addEventListener("click", () => {
      family = chip.dataset.family;
      for (const c of chips) c.setAttribute("aria-pressed", c === chip ? "true" : "false");
      apply();
    });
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
document.querySelector('.creator-steps [aria-current="step"]')?.scrollIntoView({ block: "nearest", inline: "center" });
