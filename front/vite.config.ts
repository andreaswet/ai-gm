import { defineConfig } from "vite";

const files = { emptyOutDir: true, assetsInlineLimit: 0 }; // the page's security rules allow files only

export default defineConfig(({ mode }) =>
  mode === "app"
    ? // The desktop app carries its own screens (front/app/main.mjs).
      { root: "app/screens", base: "/", build: { outDir: "../built", ...files } }
    : {
        // The server hands out the built files at /play (src/aigm/web/front.py).
        root: "browser",
        base: "/play/",
        build: { outDir: "../../src/aigm/web/front", ...files },
        // `npm run dev` beside a server on port 8000.
        server: { proxy: { "/api": "http://127.0.0.1:8000", "/static": "http://127.0.0.1:8000", "/play/look": "http://127.0.0.1:8000" } },
      },
);
