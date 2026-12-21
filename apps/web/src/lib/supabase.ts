import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = (import.meta.env.VITE_SUPABASE_URL ?? "").trim();
const anonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY ?? "").trim();

function looksConfigured(value: string): boolean {
  if (!value) {
    return false;
  }
  const lowered = value.toLowerCase();
  if (lowered.startsWith("your-") || lowered.includes("your-project-ref")) {
    return false;
  }
  return lowered !== "changeme" && lowered !== "replace-me";
}

export const isSupabaseConfigured =
  looksConfigured(url) &&
  looksConfigured(anonKey) &&
  (url.startsWith("http://") || url.startsWith("https://"));

// Auth only. The session token stays in sessionStorage (never localStorage),
// and no health data is written to browser storage by this client.
export const supabase: SupabaseClient | null = isSupabaseConfigured
  ? createClient(url, anonKey, {
      auth: {
        persistSession: true,
        storage: window.sessionStorage,
        autoRefreshToken: true,
        detectSessionInUrl: false,
        flowType: "pkce",
      },
    })
  : null;
