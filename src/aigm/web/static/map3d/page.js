// The Map tab's 3D map (D-205). The page already shows the flat picture; this draws the
// pack's hex layout over it when the browser can, and leaves the picture when it cannot.

import { LIGHTING, createMap, supported } from "./view.js";

const box = document.querySelector(".map3d");
const figure = box?.closest(".campaign-map");
const loading = figure?.querySelector(".map3d-loading");

// The player's own choice of detail, kept on this device; without one the map picks by screen.
const DETAIL = "map3d-detail";
function savedDetail() {
  try {
    const saved = localStorage.getItem(DETAIL);
    return saved === "high" || saved === "low" ? saved : undefined;
  } catch {
    return undefined;
  }
}

async function start() {
  const reply = await fetch(box.dataset.src);
  if (!reply.ok) throw new Error(`No map layout (${reply.status})`);
  const data = await reply.json();
  const links = [...box.querySelectorAll("[data-place]")];
  const places = links.map((a) => ({ id: a.dataset.place, name: a.textContent.trim(), x: +a.dataset.x, y: +a.dataset.y }));
  const stage = box.querySelector(".map3d-stage");
  box.hidden = false;

  const show = (place) => {
    location.replace(`#map-place-${place}`);
    document.getElementById(`map-place-${place}`)?.scrollIntoView({ block: "nearest" });
  };
  const map = createMap(stage, data, {
    lighting: LIGHTING[box.dataset.part] ? box.dataset.part : "afternoon",
    places,
    quality: savedDetail(),
    label: box.dataset.label,
    still: matchMedia("(prefers-reduced-motion: reduce)").matches,
    onHex: (hex) => {
      const place = hex.place ?? hex.places[0];
      if (place) show(place);
    },
  });
  const hexOf = (a) => map.placeHex(a.dataset.place) ?? map.grid.id(...map.grid.at(...map.grid.fromPercent(+a.dataset.x, +a.dataset.y)));
  map.setMarks(links.filter((a) => a.dataset.job).map((a) => ({ hex: hexOf(a), kind: "job", title: a.dataset.job })));
  const here = links.find((a) => a.dataset.place === box.dataset.here);
  if (here) map.setHere(hexOf(here));
  for (const a of links) a.addEventListener("click", () => map.focus(hexOf(a)));

  const dialog = document.getElementById("map-full");
  const details = figure.querySelector(".map-details");
  const actions = {
    reset: () => map.resetView(),
    names: (button) => {
      const on = !map.layers.names;
      map.setLayer("names", on);
      button.textContent = on ? "Hide names" : "Show names";
    },
    // The other detail level needs the whole map redrawn, so the page loads again.
    detail: () => {
      try {
        localStorage.setItem(DETAIL, map.quality === "high" ? "low" : "high");
        location.reload();
      } catch {
        // Storage is off: the choice cannot be kept, so the map stays as it is.
      }
    },
    // Full screen moves the one map, and the place text, into the dialog and back.
    full: () => {
      dialog.append(stage, ...(details ? [details] : []));
      dialog.showModal();
    },
  };
  dialog.addEventListener("close", () => {
    box.prepend(stage);
    if (details) figure.append(details);
  });
  box.addEventListener("click", (event) => {
    const button = event.target.closest("[data-map3d]");
    if (button) actions[button.dataset.map3d](button);
  });
  box.querySelector("[data-map3d=detail]").textContent = map.quality === "high" ? "Less detail" : "More detail";
  figure.classList.add("map3d-on");
  const hint = figure.querySelector(".map-instructions");
  if (hint) hint.textContent = "Choose a name on the map to read about a place.";
}

if (box && supported()) {
  loading.hidden = false;
  start()
    .catch((error) => {
      console.warn("The 3D map could not be drawn; showing the picture.", error);
      box.hidden = true;
    })
    .finally(() => {
      loading.hidden = true;
    });
}
