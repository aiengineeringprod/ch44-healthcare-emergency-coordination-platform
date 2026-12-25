/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3044,
    proxy: {
      "/api": { target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8044", changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, "") },
      "/docs": { target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8044", changeOrigin: true },
      "/openapi.json": { target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8044", changeOrigin: true },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    globals: false,
  },
});
