import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { apiFetch, errorMessage } from "../lib/api";
import { isSupabaseConfigured } from "../lib/supabase";

const PENDING_INVITE_KEY = "arogya.pendingInvite";

async function redeemInvite(code: string): Promise<void> {
  await apiFetch("/api/v1/pilot/invite-codes/redeem", {
    method: "POST",
    body: { code },
  });
}

export default function LoginPage() {
  const { t } = useTranslation();
  const { status, user, signIn, signUp, signOut } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const configured = isSupabaseConfigured;

  if (status === "ready" && user) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setInfo(null);
    if (!configured) {
      setError(t("login.notConfigured"));
      return;
    }
    if (!email.trim() || !password) {
      setError(t("login.failed"));
      return;
    }
    const code = inviteCode.trim();
    if (mode === "signup" && !code) {
      setError(t("login.inviteRequired"));
      return;
    }
    setBusy(true);
    try {
      if (mode === "signin") {
        await signIn(email.trim(), password);
        const pending = window.sessionStorage.getItem(PENDING_INVITE_KEY);
        if (pending) {
          try {
            await redeemInvite(pending);
            window.sessionStorage.removeItem(PENDING_INVITE_KEY);
          } catch (caught) {
            await signOut();
            throw caught;
          }
        }
        navigate("/", { replace: true });
      } else {
        const result = await signUp(email.trim(), password);
        if (result.needsConfirmation) {
          try {
            window.sessionStorage.setItem(PENDING_INVITE_KEY, code);
          } catch {
            // Invite code is only remembered for this tab.
          }
          setInfo(t("login.signUpDoneInvite"));
          setMode("signin");
        } else {
          try {
            await redeemInvite(code);
          } catch (caught) {
            await signOut();
            throw caught;
          }
          window.sessionStorage.removeItem(PENDING_INVITE_KEY);
          navigate("/", { replace: true });
        }
      }
    } catch (caught) {
      setError(
        caught instanceof Error && caught.message !== "not-configured"
          ? errorMessage(caught)
          : t("login.failed"),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-md flex-col justify-center px-4 py-8">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
          {t("app.name")}
        </p>
        <h1 className="mt-1 text-xl font-bold text-slate-900">{t("login.title")}</h1>
        <p className="mt-2 text-xs text-slate-600">{t("common.guidance")}</p>

        <div className="mt-5 flex rounded-lg border border-slate-200 bg-slate-50 p-1">
          <button
            type="button"
            onClick={() => setMode("signin")}
            aria-pressed={mode === "signin"}
            className={`flex-1 rounded-md px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
              mode === "signin" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            {t("login.signInTab")}
          </button>
          <button
            type="button"
            onClick={() => setMode("signup")}
            aria-pressed={mode === "signup"}
            className={`flex-1 rounded-md px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
              mode === "signup" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            {t("login.signUpTab")}
          </button>
        </div>

        {!configured ? (
          <p
            role="alert"
            className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          >
            {t("login.notConfigured")}
          </p>
        ) : null}

        <form onSubmit={(event) => void handleSubmit(event)} className="mt-4 space-y-4" noValidate>
          <div>
            <label htmlFor="login-email" className="block text-sm font-medium text-slate-800">
              {t("login.email")}
            </label>
            <input
              id="login-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
            />
          </div>
          <div>
            <label htmlFor="login-password" className="block text-sm font-medium text-slate-800">
              {t("login.password")}
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
              required
              minLength={6}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
            />
          </div>
          {mode === "signup" ? (
            <div>
              <label htmlFor="login-invite" className="block text-sm font-medium text-slate-800">
                {t("login.inviteCode")}
              </label>
              <input
                id="login-invite"
                name="invite"
                type="text"
                autoCapitalize="characters"
                value={inviteCode}
                onChange={(event) => {
                  setInviteCode(event.target.value.toUpperCase());
                  if (error) setError(null);
                }}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base uppercase text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
              <p className="mt-1 text-xs text-slate-600">{t("login.inviteHint")}</p>
            </div>
          ) : null}
          {error ? (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
              {error}
            </p>
          ) : null}
          {info ? (
            <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-900">
              {info}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={busy || !configured}
            className="w-full rounded-lg bg-arogya-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy
              ? t("login.signingIn")
              : mode === "signin"
                ? t("login.signIn")
                : t("login.signUp")}
          </button>
        </form>

        <button
          type="button"
          onClick={() => setMode(mode === "signin" ? "signup" : "signin")}
          className="mt-4 text-left text-xs font-medium text-arogya-800 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-2"
        >
          {mode === "signin" ? t("login.needAccount") : t("login.haveAccount")}
        </button>
        <p className="mt-3 text-xs text-slate-500">{t("app.demoNote")}</p>
        <div className="mt-3 flex flex-wrap gap-3 text-xs">
          <Link to="/demo" className="font-medium text-arogya-800 hover:underline">
            {t("demo.view")}
          </Link>
          <Link to="/status" className="font-medium text-arogya-800 hover:underline">
            {t("support.statusLink")}
          </Link>
          <Link to="/support" className="font-medium text-arogya-800 hover:underline">
            {t("support.contactButton")}
          </Link>
        </div>
      </div>
    </main>
  );
}
