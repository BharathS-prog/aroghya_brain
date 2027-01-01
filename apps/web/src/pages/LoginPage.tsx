import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { apiBaseUrl, apiFetch, errorMessage } from "../lib/api";
import { isSupabaseConfigured } from "../lib/supabase";

interface SignupOtpStart {
  signup_id: string;
  sent: boolean;
  expires_at: string;
  email: string;
  phone: string;
  sms_required?: boolean;
  resend_after_seconds: number;
}

export default function LoginPage() {
  const { t } = useTranslation();
  const { status, user, signIn } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [signupStep, setSignupStep] = useState<"details" | "otp">("details");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [signupId, setSignupId] = useState("");
  const [sentTo, setSentTo] = useState<{ email: string; phone: string } | null>(null);
  const [smsRequired, setSmsRequired] = useState(false);
  const [resendWait, setResendWait] = useState(0);
  const [emailCode, setEmailCode] = useState("");
  const [phoneCode, setPhoneCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const configured = isSupabaseConfigured;

  useEffect(() => {
    if (resendWait <= 0) {
      return;
    }
    const timer = window.setTimeout(() => setResendWait(resendWait - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [resendWait]);

  useEffect(() => {
    let active = true;
    fetch(`${apiBaseUrl()}/api/health`, { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: { sms_otp_required?: unknown } | null) => {
        if (active && typeof data?.sms_otp_required === "boolean") {
          setSmsRequired(data.sms_otp_required);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  if (status === "ready" && user) {
    return <Navigate to="/" replace />;
  }

  const clearMessages = () => {
    setError(null);
  };

  const switchMode = (next: "signin" | "signup") => {
    setMode(next);
    setSignupStep("details");
    setSignupId("");
    setSentTo(null);
    setResendWait(0);
    setEmailCode("");
    setPhoneCode("");
    clearMessages();
  };

  const requestCodes = async (): Promise<SignupOtpStart> => {
    const result = await apiFetch<SignupOtpStart>("/api/v1/signup/otp/request", {
      method: "POST",
      body: { email: email.trim(), phone: phone.trim() },
    });
    setSignupId(result.signup_id);
    setSentTo({
      email: result.email || email.trim(),
      phone: result.phone || phone.trim(),
    });
    setSmsRequired(result.sms_required !== false);
    setResendWait(result.resend_after_seconds > 0 ? result.resend_after_seconds : 60);
    setSignupStep("otp");
    return result;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    clearMessages();
    if (!configured) {
      setError(t("login.notConfigured"));
      return;
    }
    if (mode === "signin") {
      if (!email.trim() || !password) {
        setError(t("login.failed"));
        return;
      }
      setBusy(true);
      try {
        await signIn(email.trim(), password);
        navigate("/", { replace: true });
      } catch (caught) {
        setError(
          caught instanceof Error && caught.message !== "not-configured"
            ? errorMessage(caught)
            : t("login.failed"),
        );
      } finally {
        setBusy(false);
      }
      return;
    }
    if (signupStep === "details") {
      if (!email.trim() || !phone.trim()) {
        setError(t("login.signUpFailed"));
        return;
      }
      if (password.length < 8) {
        setError(t("login.passwordMin"));
        return;
      }
      setBusy(true);
      try {
        await requestCodes();
      } catch (caught) {
        setError(errorMessage(caught));
      } finally {
        setBusy(false);
      }
      return;
    }
    const emailOtp = emailCode.trim();
    const phoneOtp = phoneCode.trim();
    if (!emailOtp || (smsRequired && !phoneOtp)) {
      setError(t(smsRequired ? "login.otpRequired" : "login.otpEmailRequired"));
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/v1/signup/otp/verify", {
        method: "POST",
        body: {
          signup_id: signupId,
          email_code: emailOtp,
          phone_code: smsRequired ? phoneOtp : "",
          password,
        },
      });
      await signIn(email.trim(), password);
      navigate("/", { replace: true });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  const handleResend = async () => {
    clearMessages();
    if (resendWait > 0) {
      return;
    }
    if (!configured) {
      setError(t("login.notConfigured"));
      return;
    }
    setBusy(true);
    try {
      await requestCodes();
      setEmailCode("");
      setPhoneCode("");
    } catch (caught) {
      setError(errorMessage(caught));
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
            onClick={() => switchMode("signin")}
            aria-pressed={mode === "signin"}
            className={`flex-1 rounded-md px-3 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
              mode === "signin" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            {t("login.signInTab")}
          </button>
          <button
            type="button"
            onClick={() => switchMode("signup")}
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
          {mode === "signin" || signupStep === "details" ? (
            <>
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
              {mode === "signup" ? (
                <div>
                  <label htmlFor="login-phone" className="block text-sm font-medium text-slate-800">
                    {t("login.phone")}
                  </label>
                  <input
                    id="login-phone"
                    name="phone"
                    type="tel"
                    inputMode="tel"
                    autoComplete="tel"
                    required
                    placeholder={t("login.phonePlaceholder")}
                    value={phone}
                    onChange={(event) => setPhone(event.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                  />
                  <p className="mt-1 text-xs text-slate-600">
                    {t(smsRequired ? "login.phoneHint" : "login.phoneHintNoSms")}
                  </p>
                </div>
              ) : null}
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
                  minLength={mode === "signup" ? 8 : 6}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                />
                {mode === "signup" ? (
                  <p className="mt-1 text-xs text-slate-600">{t("login.passwordMin")}</p>
                ) : null}
              </div>
            </>
          ) : (
            <>
              {sentTo ? (
                <p
                  role="status"
                  className="rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-900"
                >
                  {smsRequired
                    ? t("login.codeSentTo", { email: sentTo.email, phone: sentTo.phone })
                    : t("login.codeSentEmailOnly", { email: sentTo.email })}
                </p>
              ) : null}
              <div>
                <label
                  htmlFor="signup-email-code"
                  className="block text-sm font-medium text-slate-800"
                >
                  {t("login.emailCode")}
                </label>
                <input
                  id="signup-email-code"
                  name="email_code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                  value={emailCode}
                  onChange={(event) => setEmailCode(event.target.value.replace(/\D/g, ""))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base tracking-widest text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                />
              </div>
              {smsRequired ? (
                <div>
                  <label
                    htmlFor="signup-phone-code"
                    className="block text-sm font-medium text-slate-800"
                  >
                    {t("login.phoneCode")}
                  </label>
                  <input
                    id="signup-phone-code"
                    name="phone_code"
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    required
                    value={phoneCode}
                    onChange={(event) => setPhoneCode(event.target.value.replace(/\D/g, ""))}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base tracking-widest text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                  />
                </div>
              ) : null}
            </>
          )}

          {error ? (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
              {error}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={busy || !configured}
            className="w-full rounded-lg bg-arogya-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {mode === "signin"
              ? busy
                ? t("login.signingIn")
                : t("login.signIn")
              : signupStep === "details"
                ? busy
                  ? t("login.sendingCode")
                  : t("login.sendCode")
                : busy
                  ? t("login.verifying")
                  : t("login.verifyCreate")}
          </button>
          {mode === "signup" && signupStep === "otp" ? (
            <div className="flex flex-wrap justify-between gap-2 text-xs">
              <button
                type="button"
                onClick={() => void handleResend()}
                disabled={busy || resendWait > 0}
                className="font-medium text-arogya-800 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {resendWait > 0
                  ? t("login.resendIn", { seconds: resendWait })
                  : t("login.resendCode")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setSignupStep("details");
                  setSignupId("");
                  setSentTo(null);
                  setResendWait(0);
                  setEmailCode("");
                  setPhoneCode("");
                  clearMessages();
                }}
                disabled={busy}
                className="font-medium text-slate-600 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-2 disabled:opacity-60"
              >
                {t("login.changeDetails")}
              </button>
            </div>
          ) : null}
        </form>

        <button
          type="button"
          onClick={() => switchMode(mode === "signin" ? "signup" : "signin")}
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
