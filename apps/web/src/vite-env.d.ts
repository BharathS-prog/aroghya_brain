/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_AI_ENGINE_URL?: string;
  readonly VITE_NOTIFIER_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
