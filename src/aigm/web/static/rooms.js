// The plan of a site's rooms (D-339): marks the room being read about, and on a narrow screen
// starts at the party's own room.
const boxes = [...document.querySelectorAll(".map-room")];
const pick = () => {
  for (const box of boxes) box.toggleAttribute("data-picked", box.hash === location.hash);
};
addEventListener("hashchange", pick);
pick();
// Beside the plan, its panel changes without moving the page.
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#map-place-"]');
  if (!link || !matchMedia("(min-width: 80rem)").matches) return;
  event.preventDefault();
  const top = scrollY;
  location.hash = link.hash;
  scrollTo(0, top);
});
const here = boxes.find((box) => box.hasAttribute("aria-current"));
const frame = document.querySelector(".room-scroll");
if (here) frame.scrollLeft = here.offsetLeft - frame.clientWidth / 2;
