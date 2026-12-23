// The roll card with spinning dice (D-155). It only shows what the engine already rolled:
// every face comes from the page, and nothing here is random.
// One block, so no name here can clash with play.js.
{
const PHI = (1 + Math.sqrt(5)) / 2;
const COS36 = Math.cos(Math.PI / 5);

// Each die is its corner points; the faces are worked out from them.
function corners(sides) {
  const signs = (points) =>
    points.flatMap(([x, y, z]) =>
      [1, -1].flatMap((a) => [1, -1].flatMap((b) => [1, -1].map((c) => [x * a, y * b, z * c]))),
    );
  const turns = (points) => points.flatMap(([x, y, z]) => [[x, y, z], [y, z, x], [z, x, y]]);
  if (sides === 4) return [[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]];
  if (sides === 6) return signs([[1, 1, 1]]);
  if (sides === 8) return turns([[1, 0, 0], [-1, 0, 0]]);
  if (sides === 12) return signs([[1, 1, 1]]).concat(turns(signs([[0, 1 / PHI, PHI]])));
  if (sides === 20) return turns(signs([[0, 1, PHI]]));
  if (sides === 10) {
    const lift = 0.105;
    const points = [[0, 0, 1], [0, 0, -1]].map(([x, y, z]) => [x, y, (z * lift * (1 + COS36)) / (1 - COS36)]);
    for (let i = 0; i < 10; i += 1) {
      const turn = (i * Math.PI) / 5;
      points.push([Math.cos(turn), Math.sin(turn), i % 2 ? lift : -lift]);
    }
    return points;
  }
  return null;
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => {
  const size = Math.hypot(...a);
  return a.map((v) => v / size);
};
const key = (a) => a.map((v) => Math.round(v * 100) + 0).join(",");
const turned = (m, p) => [dot(m[0], p), dot(m[1], p), dot(m[2], p)];
const times = (a, b) => a.map((row) => [0, 1, 2].map((c) => row[0] * b[0][c] + row[1] * b[1][c] + row[2] * b[2][c]));
const spinX = (t) => [[1, 0, 0], [0, Math.cos(t), -Math.sin(t)], [0, Math.sin(t), Math.cos(t)]];
const spinY = (t) => [[Math.cos(t), 0, Math.sin(t)], [0, 1, 0], [-Math.sin(t), 0, Math.cos(t)]];

// A die's faces: their corners in order, the way they point, which way is up for the number,
// and the numbers themselves. Opposite faces add up to one more than the sides, as on a real die.
function build(sides) {
  const points = corners(sides);
  if (!points) return null;
  const far = Math.max(...points.map((p) => Math.hypot(...p)));
  const scaled = [...new Map(points.map((p) => [key(p), p.map((v) => v / far)])).values()];
  const found = new Map();
  for (let a = 0; a < scaled.length; a += 1) {
    for (let b = a + 1; b < scaled.length; b += 1) {
      for (let c = b + 1; c < scaled.length; c += 1) {
        let normal = cross(sub(scaled[b], scaled[a]), sub(scaled[c], scaled[a]));
        if (Math.hypot(...normal) < 1e-6) continue;
        normal = unit(normal);
        let depth = dot(normal, scaled[a]);
        if (depth < 0) {
          normal = normal.map((v) => -v);
          depth = -depth;
        }
        if (found.has(key(normal)) || scaled.some((p) => dot(normal, p) > depth + 1e-6)) continue;
        const ring = scaled.filter((p) => Math.abs(dot(normal, p) - depth) < 1e-6);
        const middle = ring[0].map((_, i) => ring.reduce((sum, p) => sum + p[i], 0) / ring.length);
        const across = unit(sub(ring[0], middle));
        const along = cross(normal, across);
        const angle = (p) => Math.atan2(dot(sub(p, middle), along), dot(sub(p, middle), across));
        ring.sort((p, q) => angle(p) - angle(q));
        // A square's number sits level with its edges; other faces point their far corner up.
        const span = (p) => Math.hypot(...sub(p, middle));
        const tip = ring.reduce((best, p) => (span(p) > span(best) + 1e-6 ? p : best));
        const top = sides === 6 ? ring[0].map((v, i) => (v + ring[1][i]) / 2) : tip;
        const up = unit(sub(top, middle));
        const reach = Math.min(...ring.map((p, i) => Math.hypot(...sub(p.map((v, j) => (v + ring[(i + 1) % ring.length][j]) / 2), middle))));
        found.set(key(normal), { ring, normal, middle, up, right: cross(up, normal), reach });
      }
    }
  }
  const faces = [...found.values()];
  let next = 1;
  faces.forEach((face) => {
    if (face.number) return;
    face.number = next;
    const other = found.get(key(face.normal.map((v) => -v)));
    if (other && other !== face) other.number = sides + 1 - next;
    next += 1;
    while (faces.some((f) => f.number === next)) next += 1;
  });
  return faces;
}

const stage = document.querySelector("#roll-show .roll-stage");
const canvas = stage?.querySelector("canvas");
const show = document.querySelector("#roll-show");
const SPIN_MS = 1600;
const SPREAD = (count) => (count === 1 ? 0.38 : 0.48); // a die's reach in its cell
const TILT = times(spinX(-0.32), spinY(0.3));
let started = 0;
let landed = false;
let dice = [];

function colours() {
  const style = getComputedStyle(document.documentElement);
  const read = (name) => style.getPropertyValue(name).trim();
  return {
    face: read("--card"),
    ink: read("--ink"),
    edge: read("--gold"),
    red: read("--red"),
    font: read("--serif"),
  };
}

// One die at ``left``, ``top`` in a square cell ``size`` wide; ``t`` runs from 0 to 1 (landed).
function drawDie(ctx, die, index, left, top, size, t, look) {
  const ease = 1 - (1 - t) ** 3;
  const rest = 1 - ease;
  const ox = left + size / 2;
  const oy = top + size / 2 - rest * size * 0.12 * Math.abs(Math.sin(t * 9));
  const scale = size * SPREAD(dice.length) * (0.6 + 0.4 * Math.min(1, t * 4));
  ctx.lineJoin = "round";
  if (!die.faces) {
    // A size with no shape here: a flat token with its number.
    ctx.beginPath();
    ctx.arc(ox, oy, scale * 0.8, 0, Math.PI * 2);
    ctx.fillStyle = look.face;
    ctx.fill();
    ctx.strokeStyle = look.edge;
    ctx.lineWidth = Math.max(1.5, size / 32);
    ctx.stroke();
    ctx.fillStyle = t < 1 ? look.ink : look.red;
    ctx.font = `600 ${Math.max(13, scale * 0.8)}px ${look.font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(die.face), ox, oy);
    return;
  }
  const goal = die.faces.find((f) => f.number === die.face) ?? die.faces[0];
  const settle = times(TILT, [goal.right, goal.up, goal.normal]);
  const way = index % 2 ? -1 : 1;
  const tumble = times(spinX(way * rest * (9 + index)), spinY(rest * (13 + 2 * index)));
  const turn = times(settle, tumble);
  for (const face of die.faces) {
    const normal = turned(turn, face.normal);
    if (normal[2] <= 0.01) continue;
    ctx.beginPath();
    face.ring.forEach((p, i) => {
      const q = turned(turn, p);
      ctx[i ? "lineTo" : "moveTo"](ox + q[0] * scale, oy - q[1] * scale);
    });
    ctx.closePath();
    ctx.fillStyle = look.face;
    ctx.fill();
    ctx.globalAlpha = 0.3 * (1 - Math.max(0, dot(normal, unit([-0.4, 0.6, 0.7]))));
    ctx.fillStyle = look.ink;
    ctx.fill();
    ctx.globalAlpha = 1;
    ctx.strokeStyle = look.edge;
    ctx.lineWidth = Math.max(1.5, size / 48);
    ctx.stroke();
    const middle = turned(turn, face.middle);
    const up = turned(turn, face.up);
    const right = turned(turn, face.right);
    const text = scale * face.reach * 1.2;
    ctx.save();
    ctx.transform(right[0], -right[1], -up[0], up[1], ox + middle[0] * scale, oy - middle[1] * scale);
    ctx.fillStyle = t >= 1 && face === goal ? look.red : look.ink;
    ctx.font = `700 ${text}px ${look.font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const lower = die.sides === 4 || die.sides === 10 ? 0 : text * 0.08;
    ctx.fillText(String(face.number), 0, lower);
    if (die.sides > 8 && (face.number === 6 || face.number === 9)) {
      ctx.fillRect(-text * 0.25, lower + text * 0.45, text * 0.5, text * 0.07); // which way up
    }
    ctx.restore();
  }
}

function draw(now) {
  const t = landed ? 1 : Math.min(1, (now - started) / SPIN_MS);
  const box = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = box.width * ratio;
  canvas.height = box.height * ratio;
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  // The grid that gives the dice the biggest cells. A number that would draw under 13 px on
  // the tilted die (14 px flat: many dice, or a d20 in a small cell) turns every die into a
  // flat token instead.
  const count = dice.length;
  let columns = 1;
  const cell = (c) => Math.min(box.width / c, box.height / Math.ceil(count / c));
  for (let c = 2; c <= count; c += 1) if (cell(c) > cell(columns)) columns = c;
  const rows = Math.ceil(count / columns);
  const size = cell(columns) * (count === 1 ? 1 : 0.96);
  const flat = dice.some((die) => die.faces && size * SPREAD(count) * die.faces[0].reach * 1.2 < 14);
  const look = colours();
  dice.forEach((die, i) => {
    const inRow = Math.min(columns, count - Math.floor(i / columns) * columns);
    const left = (box.width - inRow * size) / 2 + (i % columns) * size;
    const top = (box.height - rows * size) / 2 + Math.floor(i / columns) * size;
    drawDie(ctx, flat ? { ...die, faces: null } : die, i, left, top, size, t, look);
  });
  if (t < 1) requestAnimationFrame(draw);
  else if (!landed) land();
}

// The dice have stopped: show the result and move on to "Read on".
function land() {
  landed = true;
  draw(0);
  show.classList.add("landed");
  const badge = show.querySelector("[data-outcome]");
  badge.textContent = badge.dataset.outcome;
  const next = show.querySelector('form[method="dialog"] button');
  next.focus({ preventScroll: true });
  stage.disabled = true;
  stage.removeAttribute("aria-label");
}

// A sent turn leaves a mark, so the card opens once on the page that answers it and never on
// a plain page load. Storage can be blocked: then the card just never opens.
document.querySelectorAll("form[data-turn]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (event.defaultPrevented) return;
    try {
      sessionStorage.setItem("roll-show", "1");
    } catch {
      // No card this turn.
    }
  });
});

let sent = false;
let seen = "";
// The same roll is not shown twice: a waiting roll's page and the page after its choice
// carry the same card. Any other page in between (an undo) lets it show again.
const mark = show ? `${window.location.pathname} ${show.dataset.roll} ${canvas.dataset.dice}` : "";
try {
  sent = sessionStorage.getItem("roll-show") === "1";
  seen = sessionStorage.getItem("roll-shown");
  sessionStorage.removeItem("roll-show");
  sessionStorage.setItem("roll-shown", mark);
} catch {
  sent = false;
}

function openCard() {
  dice = canvas.dataset.dice.split(" ").map((pair) => {
    const [sides, face] = pair.split(":").map(Number);
    return { sides, face, faces: build(sides) };
  });
  show.showModal();
  stage.focus();
  started = performance.now();
  requestAnimationFrame(draw);
  // A click or tap on the dice (Space or Enter too) stops them at once on the result.
  stage.addEventListener("click", () => {
    if (!landed) land();
  });
  show.addEventListener("click", (event) => {
    const box = show.getBoundingClientRect();
    const outside =
      event.target === show &&
      (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom);
    if (outside || event.target.closest("[data-dice-turn]")) show.close();
  });
  const latest = document.querySelector("#latest-turn");
  const panel = document.querySelector("#dice-panel");
  show.addEventListener("close", () => {
    landed = true;
    if (!panel?.open) latest?.focus();
  });
  // The drawer opened from the card has no opener left to give focus back to.
  panel?.addEventListener("close", () => {
    if (document.activeElement === document.body || panel.contains(document.activeElement)) latest?.focus();
  });
}

// After the page has loaded: the browser's own move to "#latest-turn" would take the focus
// from the dice, and then Space and Enter would not stop them.
if (show && sent && mark !== seen && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  if (document.readyState === "complete") openCard();
  else window.addEventListener("load", () => setTimeout(openCard));
}
}
