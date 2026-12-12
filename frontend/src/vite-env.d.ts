/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_HELIOGUARD_DATA_MODE?: "fixture" | "http";
  readonly VITE_HELIOGUARD_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
