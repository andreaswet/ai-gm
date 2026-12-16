// Light or dark: the choice saved on this device, else the device's own setting.
// Loaded in the head without defer so the page never paints in the wrong look.
const root = document.documentElement;
let saved = null;
try {
  saved = localStorage.getItem("theme");
} catch {
  // Storage can be blocked; the device setting still applies.
}
root.dataset.theme =
  saved ?? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");

document.addEventListener("click", (event) => {
  if (!event.target.closest("[data-theme-switch]")) return;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem("theme", root.dataset.theme);
  } catch {
    // The switch still works for this page.
  }
});

// A button with data-opens shows the dialog of that id (a person's profile).
document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-opens]");
  if (opener) document.getElementById(opener.dataset.opens)?.showModal();
});
