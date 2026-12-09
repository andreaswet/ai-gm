// Character creator: search and family chips filter the option grid (#223).
(() => {
  const items = [...document.querySelectorAll(".option-grid li")];
  const search = document.querySelector("[data-filter]");
  const chips = [...document.querySelectorAll(".chip")];
  const apply = () => {
    const text = (search?.value || "").toLowerCase();
    const on = chips.filter((c) => c.getAttribute("aria-pressed") === "true").map((c) => c.dataset.family);
    for (const li of items) {
      li.hidden = !li.dataset.text.includes(text) || (on.length > 0 && !on.includes(li.dataset.family));
    }
  };
  search?.addEventListener("input", apply);
  for (const chip of chips) {
    chip.addEventListener("click", () => {
      chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") === "true" ? "false" : "true");
      apply();
    });
  }
})();
document.querySelector('.creator-steps [aria-current="step"]')?.scrollIntoView({ block: "nearest", inline: "center" });
