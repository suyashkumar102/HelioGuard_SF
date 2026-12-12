import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { viteStaticCopy } from "vite-plugin-static-copy";

const cesiumAssets = "node_modules/cesium/Build/Cesium/";
const cesiumStatic = "cesiumStatic";

export default defineConfig(({ mode }) => {
  const apiTarget = loadEnv(mode, ".", "HELIOGUARD_DEV_").HELIOGUARD_DEV_API_TARGET ?? "http://127.0.0.1:8000";
  const proxy = { "/api": apiTarget, "/health": apiTarget };
  return {
    define: {
      CESIUM_BASE_URL: JSON.stringify("/" + cesiumStatic + "/"),
    },
    plugins: [
      react(),
      viteStaticCopy({
        targets: ["Assets", "ThirdParty", "Widgets", "Workers"].map((directory) => ({
          src: cesiumAssets + directory,
          dest: cesiumStatic,
        })),
      }),
    ],
    server: { port: 5173, proxy },
    preview: { proxy },
    build: { license: { fileName: "dependency-licenses.md" } },
    test: {
      environment: "jsdom",
      setupFiles: "./src/tests/setup.ts",
      env: { VITE_HELIOGUARD_DATA_MODE: "fixture" },
    },
  };
});
