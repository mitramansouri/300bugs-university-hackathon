/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend runs on :8010 by default (8000 is often taken by Docker Desktop).
// Override with PIPESCOUT_API_URL=http://localhost:9000 npm run dev
const api = process.env.PIPESCOUT_API_URL ?? "http://localhost:8010";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": api,
      "/files": api,
    },
  },
  test: {
    include: ["tests/**/*.test.ts"],
  },
});
