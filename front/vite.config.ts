import { readFileSync } from "node:fs";
import { defineConfig, type Plugin } from "vite";

const files = { emptyOutDir: true, assetsInlineLimit: 0 }; // the page's security rules allow files only

// The platform's lettering. The app needs it before it knows a server that could send it.
const lettering: Plugin = {
  name: "lettering",
  generateBundle() {
    for (const name of ["SourceSerif4.woff2", "sourceserif4-OFL.txt"]) {
      const source = readFileSync(new URL(`../src/aigm/web/static/fonts/${name}`, import.meta.url));
      this.emitFile({ type: "asset", fileName: `static/fonts/${name}`, source });
    }
  },
};

export default defineConfig(({ mode }) =>
  mode === "app"
    ? // The desktop app carries its own screens (front/app/main.mjs).
      { root: "app/screens", base: "/", build: { outDir: "../built", ...files }, plugins: [lettering] }
    : {
        // The server hands out the built files at /play (src/aigm/web/front.py).
        root: "browser",
        base: "/play/",
        build: { outDir: "../../src/aigm/web/front", ...files },
        // `npm run dev` beside a server on port 8000.
        server: { proxy: { "/api": "http://127.0.0.1:8000", "/static": "http://127.0.0.1:8000", "/play/look": "http://127.0.0.1:8000" } },
      },
);
