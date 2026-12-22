import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Card, PageHeader } from "../components/ui";

const SUPPORT_EMAIL = import.meta.env.VITE_SUPPORT_EMAIL || "support@arogyabrain.local";

export default function SupportPage() {
  const { t } = useTranslation();
  const params = new URLSearchParams(window.location.search);
  const report = params.get("report") === "wrong";
  const mailto = `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(
    report ? "Report a wrong result" : "Support request",
  )}`;

  return (
    <div>
      <PageHeader title={t("support.title")} subtitle={t("support.subtitle")} />
      <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
        <p className="font-semibold">{t("support.disclaimerTitle")}</p>
        <p className="mt-1" data-testid="support-disclaimer">
          {t("common.guidance")}
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("support.contactTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("support.contactBody")}</p>
          <a
            href={mailto}
            className="mt-3 inline-flex rounded-lg bg-arogya-700 px-3 py-2 text-sm font-semibold text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
          >
            {t("support.contactButton")}
          </a>
          <p className="mt-2 text-xs text-slate-600">{SUPPORT_EMAIL}</p>
        </Card>
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("support.reportTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("support.reportBody")}</p>
          <Link
            to="/support?report=wrong"
            className="mt-3 inline-flex rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-900 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
          >
            {t("support.reportButton")}
          </Link>
          <p className="mt-2 text-xs text-slate-600">{t("support.reportHint")}</p>
        </Card>
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("support.statusTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("support.statusBody")}</p>
          <Link
            to="/status"
            className="mt-3 inline-flex text-sm font-medium text-arogya-800 underline-offset-2 hover:underline"
          >
            {t("support.statusLink")}
          </Link>
        </Card>
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("support.plansTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("support.plansBody")}</p>
          <Link
            to="/plans"
            className="mt-3 inline-flex text-sm font-medium text-arogya-800 underline-offset-2 hover:underline"
          >
            {t("nav.plans")}
          </Link>
        </Card>
      </div>
    </div>
  );
}
