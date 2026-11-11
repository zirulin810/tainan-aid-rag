import { defineConfig } from "vitest/config";

// library mode：打包成一個獨立的 widget.js，網站加一行 <script> 就能用
export default defineConfig({
  build: {
    lib: {
      entry: "src/main.ts",
      name: "TainanAidWidget",
      formats: ["iife"],
      fileName: () => "widget.js",
    },
    target: "es2020",
  },
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
  test: { environment: "jsdom" },
});
