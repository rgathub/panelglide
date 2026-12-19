import { defineConfig } from "vite";

export default defineConfig({
  // The server's security policy blocks data: addresses, so nothing may be inlined
  build: { outDir: "../src/panelglide/static", emptyOutDir: true, assetsInlineLimit: 0 },
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
});
