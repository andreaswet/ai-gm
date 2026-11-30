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
if (alert) alert.scrollIntoView({ block: "nearest" });
