# D-428 · The desktop app carries its own screens and passes requests on

**Date:** 2026-12-29

**Completes:** D-402 and D-419, which left open how the app is put together (#1381).

**Decision:** The desktop app is an Electron window in `front/app/`.
- **It has its own copy of the screens,** built from `front/app/screens/` and the shared parts, and never shows a page from the server. So it can have screens and artwork that the browser doesn't get, and an old app keeps working beside a newer server (D-408).
- **The page asks at one address, `aigm://game`, and the app passes on what belongs to the game:** the data interface, the games' looks, fonts and pictures. Everything else is refused. The platform's lettering is in the app too, for a first start without a server. The page itself never reaches the network and never sees the sign-in cookie, which matters because it shows words from the AI. The shared parts work unchanged, and the server isn't opened to other sites, as D-408 asks.
- **One server at a time.** The player pastes an invitation link, which holds the address and the key, or types the address. Changing it clears the old server's sign-in from the app. Only https is accepted, except for a server on the same computer. Redirects are refused.
- **Links to anything outside open in the player's own browser,** also today's pages, which only the owner can use.
- **What differs between the versions is one `Edition`,** which each hands to the shared `App`.
- **Electron is installed only in `front/app/`,** so the server's image and the browser version don't carry it. It has to be kept up to date, since it holds a whole browser.
- **Tests run the app itself,** without a screen, against the same server as the browser's tests.

**Not here yet (#1338):** a Windows package, offered updates, the finest artwork, and the app's own full-screen play screen, which waits for Andreas's yes to the look (D-421). Until then an open campaign shows the plain layout.

**Why:** Loading the server's page in the window would be less code, but then the app could never look different, and a page from the network would sit next to the app's own powers. Sending requests straight from the page to the server would mean opening the server to other origins. This rules out node access in the page, and signing in to several servers at once.

**Status:** accepted
