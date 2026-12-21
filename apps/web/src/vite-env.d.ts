/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_AI_ENGINE_URL?: string;
  readonly VITE_NOTIFIER_URL?: string;
  readonly VITE_API_URL?: string;
  readonly VITE_SUPABASE_URL?: string;
  readonly VITE_SUPABASE_ANON_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
