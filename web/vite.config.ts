import { defineConfig, type Plugin } from "vite";

/** Builds src/sw.ts as /sw.js, with the names of the app's files in it. Another build has other names, so browsers notice the new one. */
const offline = (): Plugin => ({
  name: "offline",
  apply: "build",
  buildStart() { this.emitFile({ type: "chunk", id: "src/sw.ts", fileName: "sw.js" }); },
  generateBundle: { order: "post", handler(_, bundle) {
    const sw = bundle["sw.js"];
    if (sw?.type !== "chunk" || sw.imports.length) this.error("sw.js must be one plain script");
    const files = ["/", ...Object.keys(bundle).filter((name) => name.startsWith("assets/")).map((name) => `/${name}`)];
    sw.code = sw.code.replaceAll("__FILES__", JSON.stringify(files));
  } },
});

export default defineConfig({
  plugins: [offline()],
  // The server's security policy blocks data: addresses, so nothing may be inlined
  build: { outDir: "../src/panelglide/static", emptyOutDir: true, assetsInlineLimit: 0 },
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
});
