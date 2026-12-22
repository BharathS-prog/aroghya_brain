import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { Card, EmptyState, LoadingState, PageHeader, errorText } from "../components/ui";
import { apiFetch } from "../lib/api";

interface ErrorEndpoint {
  endpoint: string;
  status_code: number;
  count: number;
}

interface MetricsPayload {
  extraction_correction_rate: number | null;
  flag_helpfulness: number | null;
  needs_confirmation_rate: number | null;
  feedback_counts: { value?: number; flag?: number; total?: number } | Record<string, number>;
  document_counts: { total?: number; needs_confirmation?: number } | Record<string, number>;
  errors_per_endpoint: ErrorEndpoint[];
  generated_at?: string;
}

export default function AdminMetricsPage() {
  const { t } = useTranslation();
  const metrics = useQuery({
    queryKey: ["admin-metrics"],
    queryFn: () => apiFetch<MetricsPayload>("/api/v1/admin/metrics"),
    retry: false,
  });

  if (metrics.isLoading) {
    return <LoadingState />;
  }
  if (metrics.error) {
    return (
      <div>
        <PageHeader title={t("metrics.title")} subtitle={t("metrics.subtitle")} />
        <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900">
          {errorText(metrics.error, t)} · {t("metrics.adminOnly")}
        </p>
      </div>
    );
  }
  const data = metrics.data;
  if (!data) {
    return <EmptyState title={t("metrics.empty")} />;
  }
  const percent = (value: number | null | undefined) =>
    value === null || value === undefined ? "—" : `${Math.round(value * 1000) / 10}%`;

  return (
    <div>
      <PageHeader title={t("metrics.title")} subtitle={t("metrics.subtitle")} />
      <p className="mb-4 rounded-lg border border-slate-200 bg-white p-2 text-xs text-slate-600">
        {t("metrics.privacy")}
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <p className="text-xs font-medium text-slate-600">{t("metrics.correctionRate")}</p>
          <p className="mt-1 text-2xl font-bold text-slate-900">
            {percent(data.extraction_correction_rate)}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-medium text-slate-600">{t("metrics.flagHelpfulness")}</p>
          <p className="mt-1 text-2xl font-bold text-slate-900">
            {percent(data.flag_helpfulness)}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-medium text-slate-600">{t("metrics.needsConfirmationRate")}</p>
          <p className="mt-1 text-2xl font-bold text-slate-900">
            {percent(data.needs_confirmation_rate)}
          </p>
        </Card>
      </div>
      <Card className="mt-4">
        <h2 className="text-base font-semibold text-slate-900">{t("metrics.errorsTitle")}</h2>
        {data.errors_per_endpoint.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">{t("metrics.noErrors")}</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-1 pr-3">{t("metrics.endpoint")}</th>
                  <th className="py-1 pr-3">{t("metrics.statusCode")}</th>
                  <th className="py-1">{t("metrics.count")}</th>
                </tr>
              </thead>
              <tbody>
                {data.errors_per_endpoint.map((item) => (
                  <tr key={`${item.endpoint}-${item.status_code}`} className="border-t border-slate-100">
                    <td className="py-1.5 pr-3 font-mono text-xs">{item.endpoint}</td>
                    <td className="py-1.5 pr-3">{item.status_code}</td>
                    <td className="py-1.5">{item.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="mt-3 text-xs text-slate-600">{t("metrics.noTrackers")}</p>
    </div>
  );
}
