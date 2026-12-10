import { defineConfig } from "vitest/config";

// public/assets is a symlink to ../../assets (the pygame client's card art),
// so both clients share one copy of the images.
export default defineConfig({
  server: { host: true, port: 5173 },
  build: { outDir: "dist", emptyOutDir: true },
  test: {
    environment: "jsdom",
    include: ["tests/unit/**/*.test.ts"],
  },
});
