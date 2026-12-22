import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import TrendChart from "../components/TrendChart";
import {
  Card,
  EmptyState,
  ErrorState,
  FlagBadge,
  GuidanceNote,
  LoadingState,
  PageHeader,
} from "../components/ui";
import { formatValue, memberLabel } from "../lib/format";
import { useMember, useTrends } from "../lib/hooks";
import type { TrendItem } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

const DIRECTION_STYLES: Record<string, string> = {
  rising: "border-orange-300 bg-orange-50 text-orange-900",
  falling: "border-sky-300 bg-sky-50 text-sky-900",
  stable: "border-emerald-300 bg-emerald-50 text-emerald-900",
  not_enough_history: "border-slate-300 bg-slate-50 text-slate-700",
};

const DIRECTION_SYMBOLS: Record<string, string> = {
  rising: "▲",
  falling: "▼",
  stable: "→",
  not_enough_history: "…",
};

function DirectionBadge({ direction }: { direction: string }) {
  const { t } = useTranslation();
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${
        DIRECTION_STYLES[direction] ?? DIRECTION_STYLES.not_enough_history
      }`}
    >
      <span aria-hidden="true">{DIRECTION_SYMBOLS[direction] ?? "…"}</span>
      {t(`trends.${direction}`, { defaultValue: direction })}
    </span>
  );
}

function TrendCard({ trend }: { trend: TrendItem }) {
  const { t } = useTranslation();
  const notEnough = trend.direction === "not_enough_history" || trend.point_count < 3;
  const riskLabel = t(`riskFlags.${trend.risk_flag}`, { defaultValue: trend.risk_label });
  const sortedPoints = [...trend.points].sort((a, b) =>
    (a.measured_at ?? "").localeCompare(b.measured_at ?? ""),
  );
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{trend.test_name}</h2>
          <p className="text-xs text-slate-600">
            {trend.point_count} {t("trends.points")}
            {trend.unit ? ` · ${trend.unit}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DirectionBadge direction={trend.direction} />
          <FlagBadge flag={trend.latest_flag} />
        </div>
      </div>

      {notEnough ? (
        <div className="mt-3">
          <EmptyState
            title={t("trends.notEnoughHistory")}
            hint={t("trends.notEnoughHistoryHint")}
          />
        </div>
      ) : (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-slate-800">
            <span className="font-medium">{riskLabel}</span>
            {trend.risk_flag !== "none" ? (
              <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-900">
                {t("trends.riskFlag")}
              </span>
            ) : null}
          </div>
          {trend.explanation ? (
            <p className="mt-2 text-sm text-slate-700">{trend.explanation}</p>
          ) : null}
          <TrendChart trend={trend} />
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600">
              {t("trends.showData")}
            </summary>
            <div className="mt-2 overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-600">
                    <th scope="col" className="px-2 py-1.5 font-medium">
                      {t("trends.date")}
                    </th>
                    <th scope="col" className="px-2 py-1.5 font-medium">
                      {t("trends.value")}
                    </th>
                    <th scope="col" className="px-2 py-1.5 font-medium">
                      {t("trends.latestFlag")}
                    </th>
                    <th scope="col" className="px-2 py-1.5 font-medium">
                      {t("trends.confirmedPoint")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortedPoints.map((point, index) => (
                    <tr key={point.lab_result_id ?? `${point.measured_at}-${index}`} className="border-b border-slate-100">
                      <td className="px-2 py-1.5 text-slate-800">{point.measured_at ?? "—"}</td>
                      <td className="px-2 py-1.5 text-slate-800">
                        {formatValue(point.value, point.unit ?? trend.unit)}
                      </td>
                      <td className="px-2 py-1.5">
                        <FlagBadge flag={point.flag} />
                      </td>
                      <td className="px-2 py-1.5 text-slate-700">
                        {point.confirmed_by_user
                          ? t("trends.confirmedPoint")
                          : t("trends.unconfirmedPoint")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
      <div className="mt-3">
        <GuidanceNote />
      </div>
    </Card>
  );
}

export default function TrendsPage() {
  const { t } = useTranslation();
  const { memberId } = useParams();
  const { familyId, isLoading: familyLoading, error: familyError } = useFamilySelection();
  const memberQuery = useMember(familyId ?? undefined, memberId);
  const trendsQuery = useTrends(familyId ?? undefined, memberId);

  if (familyLoading || memberQuery.isLoading || trendsQuery.isLoading) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (memberQuery.error) {
    return <ErrorState error={memberQuery.error} onRetry={() => void memberQuery.refetch()} />;
  }
  if (trendsQuery.error) {
    return <ErrorState error={trendsQuery.error} onRetry={() => void trendsQuery.refetch()} />;
  }
  if (!memberQuery.data || !trendsQuery.data) {
    return <EmptyState title={t("app.notFound")} />;
  }
  const member = memberQuery.data;
  const trends = trendsQuery.data.trends;

  return (
    <div>
      <PageHeader
        title={`${t("trends.title")} · ${memberLabel(member)}`}
        subtitle={t("trends.subtitle")}
        actions={
          <>
            <Link
              to={`/members/${member.id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("review.backToMember")}
            </Link>
            <Link
              to={`/members/${member.id}/care-plan`}
              className="rounded-lg bg-arogya-700 px-3 py-2 text-sm font-medium text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
            >
              {t("member.openCarePlan")}
            </Link>
          </>
        }
      />

      {trendsQuery.data.review_notice ? (
        <div
          role="note"
          className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {t("common.unreviewedNotice")}
          {trendsQuery.data.unreviewed_items?.length
            ? ` (${trendsQuery.data.unreviewed_items.length})`
            : ""}
        </div>
      ) : null}

      {trends.length === 0 ? (
        <EmptyState title={t("trends.empty")} />
      ) : (
        <div className="space-y-4">
          {trends.map((trend) => (
            <TrendCard key={trend.test_name} trend={trend} />
          ))}
        </div>
      )}
    </div>
  );
}
