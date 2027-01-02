import { useTranslation } from "react-i18next";

import StartProfileCard from "../components/StartProfileCard";
import {
  Card,
  CitationDetails,
  EmptyState,
  ErrorState,
  GuidanceNote,
  LoadingState,
  PageHeader,
  SeverityBadge,
} from "../components/ui";
import { formatPrice } from "../lib/format";
import { useMedicineSafety, useMembers } from "../lib/hooks";
import { useFamilySelection } from "../lib/useFamily";

export default function MedicineSafetyPage() {
  const { t } = useTranslation();
  const {
    families,
    familyId,
    family,
    selectFamily,
    isLoading: familyLoading,
    error: familyError,
  } = useFamilySelection();
  const membersQuery = useMembers(familyId ?? undefined);
  const members = membersQuery.data ?? [];
  const safetyQuery = useMedicineSafety(familyId ?? undefined);

  if (familyLoading || (familyId && membersQuery.isLoading)) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (!familyId || !family) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <StartProfileCard familyId={null} />
      </div>
    );
  }
  if (membersQuery.error) {
    return <ErrorState error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />;
  }
  if (members.length === 0) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <StartProfileCard familyId={familyId} />
      </div>
    );
  }
  if (safetyQuery.isLoading) {
    return <LoadingState />;
  }
  if (safetyQuery.error) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <ErrorState error={safetyQuery.error} onRetry={() => void safetyQuery.refetch()} />
      </div>
    );
  }
  const data = safetyQuery.data;
  if (!data) {
    return <EmptyState title={t("app.notFound")} />;
  }

  return (
    <div>
      <PageHeader
        title={t("safety.title")}
        subtitle={`${family.name} · ${t("safety.subtitle")}`}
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

      {data.review_notice ? (
        <div
          role="note"
          className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {t("common.unreviewedNotice")}
          {data.unreviewed_items?.length ? ` (${data.unreviewed_items.length})` : ""}
        </div>
      ) : null}

      <div className="mb-4">
        <GuidanceNote />
      </div>

      <section aria-labelledby="safety-findings" className="space-y-4">
        <h2 id="safety-findings" className="text-base font-semibold text-slate-900">
          {t("safety.findings")}
        </h2>
        {data.findings.length === 0 ? (
          <EmptyState title={t("safety.noFindings")} />
        ) : (
          <ul className="space-y-3">
            {data.findings.map((finding, index) => (
              <li key={`${finding.category}-${index}`}>
                <Card>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {finding.title ?? finding.category.replace(/_/g, " ")}
                      </h3>
                      <p className="mt-0.5 text-xs text-slate-600">
                        {[finding.member_name, ...finding.medicine_names]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                    <SeverityBadge severity={finding.severity} />
                  </div>
                  <p className="mt-2 text-sm text-slate-800">{finding.description}</p>
                  {finding.evidence ? (
                    <p className="mt-1 text-xs text-slate-600">{finding.evidence}</p>
                  ) : null}
                  <CitationDetails citations={finding.citations} />
                  <div className="mt-3">
                    <GuidanceNote />
                  </div>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="safety-matrix" className="mt-6 space-y-3">
        <h2 id="safety-matrix" className="text-base font-semibold text-slate-900">
          {t("safety.matrix")}
        </h2>
        {data.interaction_matrix.length === 0 ||
        data.interaction_matrix.every((member) => member.medicines.length === 0) ? (
          <EmptyState title={t("safety.noMedicines")} />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {data.interaction_matrix.map((member) => (
              <Card key={member.member_id}>
                <h3 className="text-sm font-semibold text-slate-900">
                  {member.nickname
                    ? `${member.nickname} (${member.member_name})`
                    : member.member_name}
                </h3>
                {member.medicines.length === 0 ? (
                  <p className="mt-2 text-xs text-slate-600">{t("safety.noMedicines")}</p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {member.medicines.map((medicine) => (
                      <li
                        key={medicine.medicine_id}
                        className="rounded-xl border border-slate-200 bg-slate-50 p-3"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <p className="text-sm font-medium text-slate-900">
                              {medicine.name}
                            </p>
                            <p className="text-xs text-slate-600">
                              {[medicine.dosage, medicine.ingredients.join(", ")]
                                .filter(Boolean)
                                .join(" · ")}
                            </p>
                          </div>
                          <SeverityBadge severity={medicine.severity} />
                        </div>
                        <CitationDetails citations={medicine.citations} />
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="safety-cost" className="mt-6 space-y-3">
        <div>
          <h2 id="safety-cost" className="text-base font-semibold text-slate-900">
            {t("safety.costSavings")}
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">{t("safety.costSubtitle")}</p>
        </div>
        {data.cost_savings.length === 0 ? (
          <EmptyState title={t("safety.noCostSavings")} />
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {data.cost_savings.map((item, index) => (
              <li key={`${item.medicine_name}-${index}`}>
                <Card>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {item.medicine_name}
                      </h3>
                      <p className="text-xs text-slate-600">
                        {[item.member_name, item.dosage, item.salt]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                    <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-900">
                      {t("common.approximate")}
                    </span>
                  </div>
                  <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <dt className="text-slate-500">{t("safety.generic")}</dt>
                      <dd className="font-medium text-slate-900">{item.generic_name}</dd>
                    </div>
                    {item.brand_name ? (
                      <div>
                        <dt className="text-slate-500">{t("safety.brandPrice")}</dt>
                        <dd className="font-medium text-slate-900">
                          {formatPrice(item.brand_price_approx_inr)}{" "}
                          <span className="font-normal text-slate-600">
                            ({t("common.approximate")})
                          </span>
                        </dd>
                      </div>
                    ) : null}
                    <div>
                      <dt className="text-slate-500">{t("safety.genericPrice")}</dt>
                      <dd className="font-medium text-slate-900">
                        {formatPrice(item.generic_price_approx_inr)}{" "}
                        <span className="font-normal text-slate-600">
                          ({t("common.approximate")})
                        </span>
                      </dd>
                    </div>
                    {item.jan_aushadhi ? (
                      <div>
                        <dt className="text-slate-500">{t("safety.jaPrice")}</dt>
                        <dd className="font-medium text-slate-900">
                          {formatPrice(item.jan_aushadhi_price_approx_inr)}{" "}
                          <span className="font-normal text-slate-600">
                            ({t("common.approximate")})
                          </span>
                        </dd>
                      </div>
                    ) : null}
                    <div>
                      <dt className="text-slate-500">{t("safety.saving")}</dt>
                      <dd className="font-medium text-slate-900">
                        {formatPrice(item.estimated_saving_approx_inr)}{" "}
                        <span className="font-normal text-slate-600">
                          ({t("common.approximate")})
                        </span>
                      </dd>
                    </div>
                    {item.pack ? (
                      <div>
                        <dt className="text-slate-500">{t("safety.pack")}</dt>
                        <dd className="font-medium text-slate-900">{item.pack}</dd>
                      </div>
                    ) : null}
                  </dl>
                </Card>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-slate-600">{t("safety.priceNote")}</p>
      </section>
    </div>
  );
}
