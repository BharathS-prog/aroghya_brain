import { useQueries } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import MemberEditModal from "../components/MemberEditModal";
import {
  Button,
  Card,
  ErrorState,
  FlagBadge,
  LoadingState,
  PageHeader,
} from "../components/ui";
import StartProfileCard from "../components/StartProfileCard";
import { apiFetch } from "../lib/api";
import { calcAge, formatValue } from "../lib/format";
import { queryKeys, useMembers } from "../lib/hooks";
import type { MemberOut, TrendsResponse } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

export default function HomePage() {
  const { t } = useTranslation();
  const { families, familyId, family, selectFamily, isLoading, error } = useFamilySelection();
  const membersQuery = useMembers(familyId ?? undefined);
  const members = membersQuery.data ?? [];
  const [editingMember, setEditingMember] = useState<MemberOut | null>(null);

  const trendQueries = useQueries({
    queries: members.map((member) => ({
      queryKey: queryKeys.trends(familyId ?? "", member.id),
      enabled: Boolean(familyId),
      queryFn: () =>
        apiFetch<TrendsResponse>(
          `/api/v1/families/${familyId}/members/${member.id}/trends`,
        ),
      retry: false,
    })),
  });

  if (isLoading) {
    return <LoadingState />;
  }
  if (error) {
    return <ErrorState error={error} />;
  }
  if (!familyId || !family) {
    return (
      <div>
        <PageHeader title={t("home.title")} />
        <StartProfileCard familyId={null} />
      </div>
    );
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-2 text-sm">
        <Link
          to="/onboarding"
          className="rounded-lg bg-arogya-700 px-3 py-2 font-semibold text-white hover:bg-arogya-800"
        >
          {t("onboarding.title")}
        </Link>
        <Link
          to="/support"
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-medium text-slate-800 hover:bg-slate-50"
        >
          {t("support.contactButton")}
        </Link>
        <Link
          to="/support?report=wrong"
          className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-medium text-amber-900 hover:bg-amber-100"
        >
          {t("support.reportButton")}
        </Link>
        <Link
          to="/status"
          className="rounded-lg px-3 py-2 font-medium text-arogya-800 hover:underline"
        >
          {t("support.statusLink")}
        </Link>
      </div>
      <PageHeader
        title={t("home.title")}
        subtitle={family.name}
        actions={
          families.length > 1 ? (
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <span>{t("nav.family")}</span>
              <select
                value={familyId}
                onChange={(event) => selectFamily(event.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                {families.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
          ) : null
        }
      />

      {membersQuery.isLoading ? <LoadingState /> : null}
      {membersQuery.error ? (
        <ErrorState error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />
      ) : null}

      {!membersQuery.isLoading && !membersQuery.error && members.length === 0 ? (
        <StartProfileCard familyId={familyId} />
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        {members.map((member, index) => {
          const age = calcAge(member.date_of_birth);
          const trendsQuery = trendQueries[index];
          const trends = trendsQuery?.data?.trends ?? [];
          const flags = trends
            .filter((item) => item.point_count > 0)
            .slice(0, 3);
          return (
            <article
              key={member.id}
              className="flex h-full flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">
                    {member.nickname ?? member.display_name}
                  </h2>
                  <p className="text-sm text-slate-600">{member.display_name}</p>
                </div>
                <span className="shrink-0 rounded-full bg-arogya-50 px-2.5 py-1 text-xs font-medium text-arogya-800">
                  {t(`member.${member.relation}`, { defaultValue: member.relation })}
                  {age !== null ? ` · ${age} ${t("home.years")}` : ""}
                </span>
              </div>

              {member.blood_group || member.allergies.length > 0 ? (
                <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-600">
                  {member.blood_group ? (
                    <span>
                      {t("member.bloodGroupLabel")}: {member.blood_group}
                    </span>
                  ) : null}
                  {member.allergies.length > 0 ? (
                    <span>
                      {t("member.allergiesLabel")}: {member.allergies.join(", ")}
                    </span>
                  ) : null}
                </p>
              ) : null}

              <div className="mt-3">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  {t("home.conditions")}
                </p>
                <ul className="mt-1.5 flex flex-wrap gap-1.5">
                  {member.conditions.length === 0 ? (
                    <li className="text-xs text-slate-500">{t("app.none")}</li>
                  ) : (
                    member.conditions.map((condition) => (
                      <li
                        key={condition}
                        className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs text-slate-700"
                      >
                        {condition.replace(/_/g, " ")}
                      </li>
                    ))
                  )}
                </ul>
              </div>

              <div className="mt-3 flex-1">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  {t("home.latestFlags")}
                </p>
                {trendsQuery?.isLoading ? (
                  <p className="mt-1 text-xs text-slate-500">{t("home.loadingFlags")}</p>
                ) : trendsQuery?.error ? (
                  <p className="mt-1 text-xs text-red-700">{t("errors.DEFAULT")}</p>
                ) : flags.length === 0 ? (
                  <p className="mt-1 text-xs text-slate-500">{t("home.noFlags")}</p>
                ) : (
                  <ul className="mt-1.5 space-y-1.5">
                    {flags.map((item) => (
                      <li key={item.test_name} className="flex flex-wrap items-center gap-1.5 text-xs">
                        <span className="font-medium text-slate-800">{item.test_name}</span>
                        <span className="text-slate-600">
                          {formatValue(item.latest_value, item.unit)}
                        </span>
                        <FlagBadge flag={item.latest_flag} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  to={`/members/${member.id}`}
                  className="rounded-lg bg-arogya-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                >
                  {t("home.openMember")}
                </Link>
                <Link
                  to={`/members/${member.id}/trends`}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
                >
                  {t("home.trends")}
                </Link>
                <Button variant="secondary" onClick={() => setEditingMember(member)}>
                  {t("member.editProfile")}
                </Button>
              </div>
            </article>
          );
        })}
      </div>

      {members.length > 0 ? (
        <Card className="mt-5">
          <p className="text-xs text-slate-600">{t("app.demoNote")}</p>
          <p className="mt-1 text-xs text-slate-600">{t("common.guidance")}</p>
          <p className="mt-1 text-xs text-slate-600">{t("common.emergencyNumbers")}</p>
        </Card>
      ) : null}

      {editingMember && familyId ? (
        <MemberEditModal
          familyId={familyId}
          member={editingMember}
          onClose={() => setEditingMember(null)}
        />
      ) : null}
    </div>
  );
}
