import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useNavigate } from "react-router-dom";

import { clearConsent, recordConsent, useAuth } from "../auth/AuthContext";
import { Button, ErrorState, LoadingState } from "../components/ui";
import { errorCode } from "../lib/api";
import { useDeleteAccount } from "../lib/hooks";

export default function ConsentPage() {
  const { t } = useTranslation();
  const { status, user, signOut } = useAuth();
  const navigate = useNavigate();
  const deleteAccount = useDeleteAccount();
  const [error, setError] = useState<unknown>(null);

  if (status === "loading") {
    return (
      <main className="mx-auto w-full max-w-2xl px-4 py-8">
        <LoadingState />
      </main>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const agree = () => {
    recordConsent(user.id);
    navigate("/", { replace: true });
  };

  const handleDelete = async () => {
    if (!window.confirm(t("consent.deleteConfirm"))) {
      return;
    }
    setError(null);
    try {
      await deleteAccount.mutateAsync();
      clearConsent(user.id);
      await signOut();
      navigate("/login", { replace: true });
    } catch (caught) {
      setError(caught);
    }
  };

  const storedItems = t("consent.stored", { returnObjects: true });
  const items = Array.isArray(storedItems) ? (storedItems as string[]) : [];

  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-8">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
          {t("app.name")}
        </p>
        <h1 className="mt-1 text-xl font-bold text-slate-900">{t("consent.title")}</h1>
        <p className="mt-1 text-sm text-slate-600">{user.email}</p>

        <section className="mt-5" aria-labelledby="consent-purpose">
          <h2 id="consent-purpose" className="text-base font-semibold text-slate-900">
            {t("consent.purposeTitle")}
          </h2>
          <p className="mt-1 text-sm text-slate-700">{t("consent.purpose")}</p>
        </section>

        <section className="mt-4" aria-labelledby="consent-stored">
          <h2 id="consent-stored" className="text-base font-semibold text-slate-900">
            {t("consent.storedTitle")}
          </h2>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
            {items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-slate-600">{t("consent.browserNote")}</p>
        </section>

        {error ? (
          <div className="mt-4">
            <ErrorState error={error} />
            {errorCode(error) === "SUPABASE_NOT_CONFIGURED" ? (
              <p className="mt-2 text-xs text-slate-600">{t("settings.serviceRoleMissing")}</p>
            ) : null}
          </div>
        ) : null}

        <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:items-center">
          <Button onClick={agree}>{t("consent.agree")}</Button>
          <Button
            variant="danger"
            onClick={() => void handleDelete()}
            disabled={deleteAccount.isPending}
          >
            {deleteAccount.isPending ? t("settings.deleting") : t("consent.deleteAccount")}
          </Button>
        </div>
        <p className="mt-3 text-xs text-slate-600">{t("consent.deleteHint")}</p>
      </div>
    </main>
  );
}
