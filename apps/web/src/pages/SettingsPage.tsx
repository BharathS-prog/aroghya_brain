import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { clearConsent, useAuth } from "../auth/AuthContext";
import { Button, Card, ErrorState, PageHeader } from "../components/ui";
import { applyLanguage, currentLanguage } from "../i18n";
import { errorCode } from "../lib/api";
import { useDeleteAccount, useExportData } from "../lib/hooks";

export default function SettingsPage() {
  const { t, i18n } = useTranslation();
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const language = currentLanguage();
  const exportMutation = useExportData();
  const deleteMutation = useDeleteAccount();
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<unknown>(null);
  const [exportError, setExportError] = useState<unknown>(null);

  const changeLanguage = (next: "en" | "ta") => {
    applyLanguage(next);
    void i18n.changeLanguage(next);
  };

  const handleExport = async () => {
    setExportStatus(null);
    setExportError(null);
    try {
      const data = await exportMutation.mutateAsync();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "arogya-export.json";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setExportStatus(t("settings.exported"));
    } catch (caught) {
      setExportError(caught);
    }
  };

  const handleDelete = async () => {
    setDeleteError(null);
    if (!window.confirm(t("settings.deleteConfirm"))) {
      return;
    }
    try {
      await deleteMutation.mutateAsync();
      if (user) {
        clearConsent(user.id);
      }
      await signOut();
      navigate("/login", { replace: true });
    } catch (caught) {
      setDeleteError(caught);
    }
  };

  return (
    <div>
      <PageHeader title={t("settings.title")} />

      <div className="space-y-4">
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("settings.language")}</h2>
          <p className="mt-1 text-xs text-slate-600">{t("settings.languageHint")}</p>
          <div
            role="group"
            aria-label={t("settings.language")}
            className="mt-3 flex flex-wrap gap-2"
          >
            <button
              type="button"
              onClick={() => changeLanguage("en")}
              aria-pressed={language === "en"}
              className={`rounded-lg px-3 py-2 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
                language === "en"
                  ? "bg-arogya-700 text-white"
                  : "border border-slate-300 bg-white text-slate-800"
              }`}
            >
              English
            </button>
            <button
              type="button"
              onClick={() => changeLanguage("ta")}
              aria-pressed={language === "ta"}
              lang="ta"
              className={`rounded-lg px-3 py-2 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
                language === "ta"
                  ? "bg-arogya-700 text-white"
                  : "border border-slate-300 bg-white text-slate-800"
              }`}
            >
              தமிழ்
            </button>
          </div>
        </Card>

        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("settings.account")}</h2>
          <p className="mt-1 break-words text-sm text-slate-800">{user?.email ?? "—"}</p>
          <p className="mt-1 text-xs text-slate-600">{t("common.guidance")}</p>
        </Card>

        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("settings.exportTitle")}</h2>
          <p className="mt-1 text-xs text-slate-600">{t("settings.exportHint")}</p>
          <div className="mt-3">
            <Button
              variant="secondary"
              onClick={() => void handleExport()}
              disabled={exportMutation.isPending}
            >
              {exportMutation.isPending ? t("settings.exporting") : t("settings.exportButton")}
            </Button>
          </div>
          {exportStatus ? (
            <p role="status" className="mt-2 text-sm text-emerald-800">
              {exportStatus}
            </p>
          ) : null}
          {exportError ? (
            <div className="mt-3">
              <ErrorState error={exportError} />
            </div>
          ) : null}
        </Card>

        <Card className="border-red-200">
          <h2 className="text-base font-semibold text-red-900">{t("settings.deleteTitle")}</h2>
          <p className="mt-1 text-xs text-slate-600">{t("settings.deleteHint")}</p>
          <div className="mt-3">
            <Button
              variant="danger"
              onClick={() => void handleDelete()}
              disabled={deleteMutation.isPending}
            >
              {deleteMutation.isPending ? t("settings.deleting") : t("settings.deleteButton")}
            </Button>
          </div>
          {deleteError ? (
            <div className="mt-3">
              <ErrorState error={deleteError} />
              {errorCode(deleteError) === "SUPABASE_NOT_CONFIGURED" ? (
                <p className="mt-2 text-xs text-slate-700">{t("settings.serviceRoleMissing")}</p>
              ) : null}
            </div>
          ) : null}
          <p className="mt-2 text-xs text-slate-600">{t("settings.signOutFirst")}</p>
        </Card>
      </div>
    </div>
  );
}
