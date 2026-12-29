// The desktop app (D-428): a window with its own copy of the screens. The screens ask for
// everything at one address, aigm://game, and this file passes what belongs to the game on to the
// player's server. So the page never talks to the network itself, and never sees the sign-in cookie.
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { app, BrowserWindow, ipcMain, Menu, protocol, screen, session, shell } from "electron";

const HOME = "aigm://game";
const BUILT = path.join(import.meta.dirname, "built");
const RULES =
  "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; " +
  "form-action 'self'; frame-ancestors 'none'";
const KINDS = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".woff2": "font/woff2",
};
const THE_GAMES = /^\/(api|static|play\/look)\/|^\/campaigns\/[^/]+\/(portrait\/[^/]+|board\/[^/]+\/picture)$/;
const PASSED_ON = ["accept", "content-type", "range"];
const THIS_COMPUTER = ["localhost", "127.0.0.1", "[::1]"];
const PATIENCE = 10_000;

protocol.registerSchemesAsPrivileged([
  { scheme: "aigm", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } },
]);

// ---- What the app remembers ----

const file = () => path.join(app.getPath("userData"), "settings.json");
let settings = {};

function recall() {
  try {
    settings = { ...JSON.parse(readFileSync(file(), "utf8")) };
  } catch {
    settings = {}; // the first start, or a damaged file
  }
  if (addressIn(String(settings.server)).url?.origin !== settings.server) delete settings.server;
  if (typeof settings.zoom !== "number") delete settings.zoom;
  const { x, y, width, height } = settings.window ?? {};
  if (![x, y, width, height].every(Number.isInteger)) delete settings.window;
}

function remember(news) {
  Object.assign(settings, news);
  try {
    writeFileSync(`${file()}.new`, JSON.stringify(settings));
    renameSync(`${file()}.new`, file());
  } catch (error) {
    console.error("The settings couldn't be saved:", error);
  }
}

// ---- The game's server ----

/** Asks the server. A redirect is refused, since only the server the player chose may answer. */
const ask = (address, init) => game().fetch(address, { redirect: "error", ...init });
const game = () => session.fromPartition("persist:game");

/** The server's address in what the player typed or pasted, or what is wrong with it. */
function addressIn(text) {
  const typed = text.trim();
  const here = THIS_COMPUTER.some((name) => new RegExp(`^${RegExp.escape(name)}(?=[:/]|$)`, "i").test(typed));
  let url;
  try {
    url = new URL(/^[a-z][a-z\d+.-]*:\/\//i.test(typed) ? typed : `${here ? "http" : "https"}://${typed}`);
  } catch {
    return { problem: "That doesn't look like an address or an invitation link." };
  }
  if (url.protocol === "http:" && !THIS_COMPUTER.includes(url.hostname)) {
    return {
      problem:
        "That address starts with http, which isn't safe over the internet. Use the https address.",
    };
  }
  if (!["http:", "https:"].includes(url.protocol)) {
    return { problem: "That doesn't look like an address or an invitation link." };
  }
  return { url };
}

/** Chooses a server, if there is a game at the address. Answers with what is wrong, or null. */
async function connect(text) {
  const { url, problem } = addressIn(String(text));
  if (problem) return problem;
  let version;
  try {
    const answer = await ask(`${url.origin}/api/version`, {
      credentials: "omit",
      signal: AbortSignal.timeout(PATIENCE),
    });
    version = await answer.json().catch(() => null);
  } catch {
    return `No answer from ${url.host}. Check the address and your connection.`;
  }
  if (typeof version?.interface !== "number") {
    return `${url.host} answers, but it isn't an AI Game Master server. Check the address.`;
  }
  if (url.origin !== settings.server) {
    // What belongs to one server stays there.
    await game().clearStorageData({ storages: ["cookies", "localstorage"] });
    remember({ server: url.origin });
  }
  return null;
}

async function answer(request) {
  const url = new URL(request.url);
  if (`${url.protocol}//${url.host}` !== HOME) return new Response(null, { status: 404 });
  const own = await ours(url.pathname);
  if (own) return own;
  if (THE_GAMES.test(url.pathname)) {
    if (!settings.server) return Response.error();
    const headers = PASSED_ON.filter((name) => request.headers.has(name)).map((name) => [
      name,
      request.headers.get(name),
    ]);
    return ask(settings.server + url.pathname + url.search, {
      method: request.method,
      headers,
      body: request.body,
      duplex: "half",
      credentials: "include",
      signal: request.signal,
    }).catch(() => Response.error());
  }
  return new Response(null, { status: 404 });
}

/** One of the app's own files. */
async function ours(asked) {
  const wanted = path.join(BUILT, asked === "/" ? "index.html" : asked);
  const kind = KINDS[path.extname(wanted)];
  if (!kind || !wanted.startsWith(BUILT + path.sep)) return null;
  const body = await readFile(wanted).catch(() => null);
  if (!body) return null;
  return new Response(body, {
    headers: {
      "Content-Type": kind,
      "Content-Security-Policy": RULES,
      "X-Content-Type-Options": "nosniff",
    },
  });
}

// ---- The window ----

/** Opens a link in the player's own browser. The game's own links go to the server. */
function outside(address) {
  const url = URL.parse(address);
  if (url === null) return;
  if (url.protocol === "aigm:") {
    if (settings.server) void shell.openExternal(settings.server + url.pathname + url.search);
  } else if (["http:", "https:"].includes(url.protocol)) void shell.openExternal(url.href);
}

function openWindow() {
  const kept = settings.window;
  const seen =
    kept &&
    screen.getAllDisplays().some(({ workArea: { x, y, width, height } }) => {
      const across = kept.x + kept.width / 2 - x;
      return across > 0 && across < width && kept.y >= y && kept.y < y + height - 40;
    });
  const room = screen.getPrimaryDisplay().workAreaSize;
  const window = new BrowserWindow({
    width: Math.min(1440, room.width),
    height: Math.min(900, room.height),
    ...(seen ? { x: kept.x, y: kept.y, width: kept.width, height: kept.height } : { center: true }),
    minWidth: Math.min(1024, room.width),
    minHeight: Math.min(640, room.height),
    title: "AI Game Master",
    show: false,
    fullscreen: settings.full === true,
    webPreferences: {
      session: game(),
      preload: path.join(import.meta.dirname, "preload.cjs"),
    },
  });
  if (settings.maximised) window.maximize();
  window.once("ready-to-show", () => window.show());
  window.on("close", () =>
    remember({
      window: window.getNormalBounds(),
      maximised: window.isMaximized(),
      full: window.isFullScreen(),
    }),
  );

  const page = window.webContents;
  page.on("will-navigate", (event) => {
    event.preventDefault();
    outside(event.url);
  });
  page.setWindowOpenHandler(({ url }) => {
    outside(url);
    return { action: "deny" };
  });
  page.on("context-menu", (_event, { isEditable, selectionText }) => {
    const roles = isEditable ? ["cut", "copy", "paste", "selectAll"] : selectionText ? ["copy"] : [];
    if (roles.length) Menu.buildFromTemplate(roles.map((role) => ({ role }))).popup({ window });
  });
  const zoom = () => page.setZoomLevel(settings.zoom ?? 0);
  page.on("did-finish-load", zoom);
  page.on("before-input-event", (event, { type, key, control, alt }) => {
    if (type !== "keyDown") return;
    const step = { "+": 1, "=": 1, "-": -1, 0: 0 }[key];
    if (key === "F11") window.setFullScreen(!window.isFullScreen());
    else if (control && !alt && step !== undefined) {
      const level = (settings.zoom ?? 0) + step * 0.5;
      remember({ zoom: step === 0 ? 0 : Math.max(-2, Math.min(4, level)) });
      zoom();
    } else return;
    event.preventDefault();
  });
  void window.loadURL(`${HOME}/`);
}

// ---- Starting ----

function listen(name, run) {
  ipcMain.handle(name, (event, ...rest) => {
    const from = event.senderFrame;
    if (from?.parent !== null || !from.url.startsWith(`${HOME}/`)) throw new Error("not the app's page");
    return run(...rest);
  });
}

function start() {
  recall();
  Menu.setApplicationMenu(null);
  for (const each of [game(), session.defaultSession]) {
    each.setSpellCheckerLanguages([]); // or it fetches word lists from Google, even when it is off
    each.setSpellCheckerEnabled(false);
  }
  game().setPermissionRequestHandler((_page, _what, reply) => reply(false));
  game().setPermissionCheckHandler(() => false);
  game().protocol.handle("aigm", answer);
  listen("server", () => settings.server ?? null);
  listen("connect", connect);
  listen("forget", () => game().clearStorageData({ storages: ["cookies"] }));
  openWindow();
}

if (app.requestSingleInstanceLock()) {
  app.on("second-instance", () => {
    const [window] = BrowserWindow.getAllWindows();
    if (window?.isMinimized()) window.restore();
    window?.focus();
  });
  app.on("window-all-closed", () => app.quit());
  void app.whenReady().then(start); // Electron isn't ready until this file has run, so no await
} else app.quit();
