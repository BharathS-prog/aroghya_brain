import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { apiBaseUrl } from "../lib/api";

interface HealthPayload {
  status?: string;
  version?: string;
  ocr?: { provider?: string } | string;
  storage?: { configured?: boolean } | string;
  supabase?: { configured?: boolean } | string;
  llm?: { enabled?: boolean } | string;
  [key: string]: unknown;
}

export default function StatusPage() {
  const { t } = useTranslation();
  const health = useQuery({
    queryKey: ["public-status"],
    queryFn: async (): Promise<HealthPayload> => {
      const response = await fetch(`${apiBaseUrl()}/health`, { cache: "no-store" });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      return (await response.json()) as HealthPayload;
    },
    retry: 0,
    refetchInterval: 30_000,
  });

  const ok = health.isSuccess && health.data?.status === "ok";
  const formatValue = (value: unknown): string => {
    if (value === null || value === undefined) return "unknown";
    if (typeof value === "string" || typeof value === "boolean") return String(value);
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  };

  return (
    <main className="mx-auto min-h-screen w-full max-w-2xl px-4 py-8">
      <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
        {t("app.name")}
      </p>
      <h1 className="mt-1 text-xl font-bold text-slate-900">{t("status.title")}</h1>
      <p className="mt-1 text-sm text-slate-600">{t("status.subtitle")}</p>

      <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        {health.isLoading ? (
          <p className="text-sm text-slate-700">{t("status.checking")}</p>
        ) : ok ? (
          <div>
            <p role="status" className="inline-flex rounded-full bg-emerald-100 px-3 py-1 text-sm font-semibold text-emerald-900">
              {t("status.operational")}
            </p>
            <dl className="mt-4 space-y-2 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-slate-600">{t("status.version")}</dt>
                <dd className="font-medium text-slate-900">{formatValue(health.data?.version)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-600">{t("status.ocr")}</dt>
                <dd className="font-medium text-slate-900">{formatValue(health.data?.ocr)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-600">{t("status.storage")}</dt>
                <dd className="font-medium text-slate-900">{formatValue(health.data?.storage)}</dd>
              </div>
            </dl>
          </div>
        ) : (
          <div>
            <p role="alert" className="inline-flex rounded-full bg-red-100 px-3 py-1 text-sm font-semibold text-red-900">
              {t("status.unavailable")}
            </p>
            <p className="mt-2 text-sm text-slate-700">{t("status.unavailableHint")}</p>
          </div>
        )}
        <p className="mt-4 text-xs text-slate-500">
          {t("status.updated")}: {health.dataUpdatedAt ? new Date(health.dataUpdatedAt).toLocaleTimeString() : "—"}
        </p>
      </div>

      <div className="mt-5 flex flex-wrap gap-3 text-sm">
        <button
          type="button"
          onClick={() => void health.refetch()}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
        >
          {t("status.refresh")}
        </button>
        <Link to="/support" className="rounded-lg px-3 py-1.5 font-medium text-arogya-800 hover:underline">
          {t("support.contactButton")}
        </Link>
        <Link to="/demo" className="rounded-lg px-3 py-1.5 font-medium text-arogya-800 hover:underline">
          {t("demo.view")}
        </Link>
      </div>
      <p className="mt-6 text-xs text-slate-600">{t("common.guidance")}</p>
    </main>
  );
}
