import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The Python API (cd backend && python -m api) listens on 8000; Vite forwards /api to it.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
