const form = document.querySelector("#composer");
const action = document.querySelector("#action");
const send = form.querySelector("button");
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

const alert = form.querySelector('[role="alert"]');
if (alert) {
  alert.scrollIntoView({ block: "nearest" });
} else if (!window.location.hash) {
  // Open where the player left off: the latest turn, or the text box before any turn.
  const latest = document.querySelector("#latest-turn") || form;
  latest.scrollIntoView({ block: "start" });
}
