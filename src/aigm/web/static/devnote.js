// Developer note window (D-188). F1 or "Write a note" takes a picture of the page first,
// then opens the note; the note, the picture and recent errors go to the server.
{ // A block, so these names stay out of the other scripts' global scope.
  const devnote = document.querySelector("#devnote");
  const form = devnote.querySelector("[data-devnote]");
  const text = form.querySelector("textarea");
  const picture = form.querySelector("#devnote-picture");
  const noPicture = form.querySelector("#devnote-no-picture");
  const sentWith = form.querySelector("#devnote-sent-with");
  const error = form.querySelector("#devnote-error");
  const status = form.querySelector("#devnote-status");
  const capturing = document.querySelector("#devnote-capturing");
  const sendButton = form.querySelector('button[type="submit"]');
  const pageErrors = [];
  let shot = null;
  let opening = false;

  window.addEventListener("error", (event) => {
    pageErrors.push(`${event.message} (${event.filename}:${event.lineno})`);
    pageErrors.splice(0, pageErrors.length - 20);
  });
  window.addEventListener("unhandledrejection", (event) => {
    pageErrors.push(`Unhandled promise rejection: ${event.reason}`);
    pageErrors.splice(0, pageErrors.length - 20);
  });

  const nextFrame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));

  async function capture() {
    // The visible part of the page, as the player sees it, without this window.
    const root = document.documentElement;
    const blob = await window.modernScreenshot.domToBlob(root, {
      type: "image/jpeg",
      quality: 0.8,
      width: window.innerWidth,
      height: window.innerHeight,
      scale: Math.min(1, 1600 / window.innerWidth),
      backgroundColor: getComputedStyle(document.body).backgroundColor,
      style: { transform: `translate(${-window.scrollX}px, ${-window.scrollY}px)` },
      filter: (node) => node !== devnote && node !== capturing,
    });
    return blob && blob.size ? blob : null;
  }

  async function openNote() {
    if (opening || devnote.open) return;
    opening = true;
    document.querySelector("details.settings")?.removeAttribute("open");
    capturing.textContent = "Taking a picture of the page…";
    await nextFrame();
    try {
      shot = await capture();
    } catch (problem) {
      pageErrors.push(`Picture of the page failed: ${problem}`);
      shot = null;
    }
    capturing.textContent = "";
    if (picture.src) URL.revokeObjectURL(picture.src);
    picture.hidden = !shot;
    noPicture.hidden = Boolean(shot);
    sentWith.hidden = !shot;
    if (shot) picture.src = URL.createObjectURL(shot);
    else picture.removeAttribute("src");
    error.hidden = true;
    status.textContent = "";
    devnote.showModal();
    text.focus();
    opening = false;
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "F1" || event.repeat) return;
    event.preventDefault(); // not the browser's help page
    openNote();
  });
  document.querySelectorAll("[data-devnote-open]").forEach((button) => {
    button.addEventListener("click", openNote);
  });

  devnote.addEventListener("close", () => {
    // Opened from the folded settings menu, focus goes back to its cogwheel.
    if (!document.activeElement || document.activeElement === document.body) {
      document.querySelector("details.settings > summary")?.focus();
    }
  });

  text.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (sendButton.disabled) return;
    const data = new FormData(form);
    data.set("page", location.pathname);
    data.set("errors", JSON.stringify(pageErrors));
    if (shot) data.set("picture", shot, "page.jpg");
    sendButton.disabled = true;
    error.hidden = true;
    status.textContent = "Saving…";
    try {
      const response = await fetch(form.action, { method: "POST", body: data });
      // A signed-out page gets the login page back, not the server's answer.
      const answer = response.ok ? await response.json() : null;
      if (!answer || answer.saved !== true) throw new Error(`HTTP ${response.status}`);
      status.textContent = "Note saved";
      setTimeout(() => {
        text.value = "";
        status.textContent = "";
        devnote.close();
        sendButton.disabled = false;
      }, 1500);
    } catch (problem) {
      status.textContent = "";
      error.hidden = false;
      sendButton.disabled = false;
    }
  });
}
