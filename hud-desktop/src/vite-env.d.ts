/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_HUD_WS_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
