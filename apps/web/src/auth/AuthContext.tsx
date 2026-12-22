import type { Session, User } from "@supabase/supabase-js";
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { isSupabaseConfigured, supabase } from "../lib/supabase";

export type AuthStatus = "loading" | "ready" | "unconfigured";

interface AuthContextValue {
  status: AuthStatus;
  user: User | null;
  session: Session | null;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string) => Promise<{ needsConfirmation: boolean }>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function consentStorageKey(userId: string): string {
  return `arogya.consent.${userId}`;
}

export function hasConsent(userId: string): boolean {
  try {
    return window.sessionStorage.getItem(consentStorageKey(userId)) === "1";
  } catch {
    return false;
  }
}

export function recordConsent(userId: string): void {
  try {
    window.sessionStorage.setItem(consentStorageKey(userId), "1");
  } catch {
    // Consent then only lasts for this page view; the app still works.
  }
}

export function clearConsent(userId: string): void {
  try {
    window.sessionStorage.removeItem(consentStorageKey(userId));
  } catch {
    // Ignore storage errors.
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<AuthStatus>(
    supabase ? "loading" : "unconfigured",
  );
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    if (!supabase) {
      return;
    }
    let active = true;
    void supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) {
          return;
        }
        setSession(data.session ?? null);
        setStatus("ready");
      })
      .catch(() => {
        if (!active) {
          return;
        }
        setSession(null);
        setStatus("ready");
      });
    const { data: listener } = supabase.auth.onAuthStateChange((event, nextSession) => {
      if (event === "SIGNED_OUT") {
        // Do not leave one account's health data in memory for the next user.
        queryClient.clear();
      }
      setSession(nextSession);
      setStatus("ready");
    });
    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, [queryClient]);

  const value = useMemo<AuthContextValue>(() => {
    return {
      status,
      user: session?.user ?? null,
      session,
      signIn: async (email, password) => {
        if (!supabase) {
          throw new Error(isSupabaseConfigured ? "Supabase is unavailable." : "not-configured");
        }
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) {
          throw new Error(error.message);
        }
      },
      signUp: async (email, password) => {
        if (!supabase) {
          throw new Error(isSupabaseConfigured ? "Supabase is unavailable." : "not-configured");
        }
        const { data, error } = await supabase.auth.signUp({ email, password });
        if (error) {
          throw new Error(error.message);
        }
        return { needsConfirmation: !data.session };
      },
      signOut: async () => {
        if (supabase) {
          try {
            await supabase.auth.signOut();
          } catch {
            // The server call can fail when the session is gone or offline.
          }
          try {
            await supabase.auth.signOut({ scope: "local" });
          } catch {
            // Ignore local storage errors.
          }
        }
        queryClient.clear();
        setSession(null);
      },
    };
  }, [queryClient, session, status]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return context;
}
