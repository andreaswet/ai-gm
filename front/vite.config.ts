import { defineConfig } from "vite";

// The server hands out the built files at /play (src/aigm/web/front.py).
export default defineConfig({
  root: "browser",
  base: "/play/",
  build: {
    outDir: "../../src/aigm/web/front",
    emptyOutDir: true,
    assetsInlineLimit: 0, // the page's security rules allow files only
  },
  // `npm run dev` beside a server on port 8000.
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/static": "http://127.0.0.1:8000", "/play/look": "http://127.0.0.1:8000" } },
});
