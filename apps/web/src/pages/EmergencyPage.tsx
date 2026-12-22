import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  GuidanceNote,
  LoadingState,
  PageHeader,
} from "../components/ui";
import { formatDateTime, memberLabel } from "../lib/format";
import { useCreateEmergency, useMember, useRevokeEmergency } from "../lib/hooks";
import type { EmergencyCreateResponse } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

export default function EmergencyPage() {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
  const { memberId } = useParams();
  const { familyId, family, isLoading: familyLoading, error: familyError } = useFamilySelection();
  const memberQuery = useMember(familyId ?? undefined, memberId);
  const createMutation = useCreateEmergency(familyId ?? undefined, memberId);
  const revokeMutation = useRevokeEmergency(familyId ?? undefined, memberId);
  const [created, setCreated] = useState<EmergencyCreateResponse | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  if (familyLoading || memberQuery.isLoading) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (memberQuery.error) {
    return <ErrorState error={memberQuery.error} onRetry={() => void memberQuery.refetch()} />;
  }
  if (!memberQuery.data || !familyId) {
    return <EmptyState title={t("app.notFound")} />;
  }
  const member = memberQuery.data;
  const isOwner = family?.role === "owner";

  const generate = async () => {
    setStatusMessage(null);
    try {
      const result = await createMutation.mutateAsync();
      setCreated(result);
    } catch {
      // Error is rendered below.
    }
  };

  const revoke = async () => {
    setStatusMessage(null);
    try {
      await revokeMutation.mutateAsync();
      setCreated(null);
      setStatusMessage(t("emergency.revoked"));
    } catch {
      // Error is rendered below.
    }
  };

  const summary = created?.summary;

  return (
    <div>
      <PageHeader
        title={`${t("emergency.title")} · ${memberLabel(member)}`}
        subtitle={t("emergency.subtitle")}
        actions={
          <>
            <Link
              to={`/members/${member.id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("review.backToMember")}
            </Link>
            {!isOwner ? null : created ? (
              <Button
                variant="danger"
                onClick={() => void revoke()}
                disabled={revokeMutation.isPending}
              >
                {revokeMutation.isPending ? t("emergency.revoking") : t("emergency.revoke")}
              </Button>
            ) : (
              <>
                <Button onClick={() => void generate()} disabled={createMutation.isPending}>
                  {createMutation.isPending ? t("emergency.creating") : t("emergency.create")}
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => void revoke()}
                  disabled={revokeMutation.isPending}
                >
                  {revokeMutation.isPending ? t("emergency.revoking") : t("emergency.revoke")}
                </Button>
              </>
            )}
          </>
        }
      />

      <div className="mb-4 space-y-2">
        <GuidanceNote />
        <p className="text-xs text-slate-600">{t("emergency.ownerOnly")}</p>
        <p className="text-xs text-slate-600">{t("emergency.publicReadOnly")}</p>
      </div>

      {createMutation.error ? (
        <div className="mb-4">
          <ErrorState error={createMutation.error} />
        </div>
      ) : null}
      {revokeMutation.error ? (
        <div className="mb-4">
          <ErrorState error={revokeMutation.error} />
        </div>
      ) : null}
      {statusMessage ? (
        <p
          role="status"
          className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-900"
        >
          {statusMessage}
        </p>
      ) : null}

      {!created ? (
        <EmptyState title={t("emergency.noActiveLink")} hint={t("emergency.keepOpen")} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="text-base font-semibold text-slate-900">{t("emergency.qrAlt")}</h2>
            <img
              src={created.qr_data_url}
              alt={t("emergency.qrAlt")}
              className="mx-auto mt-3 h-56 w-56 max-w-full rounded-xl border border-slate-200 bg-white p-2"
            />
            <p className="mt-2 text-xs text-slate-600">{t("emergency.qrHint")}</p>
            <dl className="mt-3 space-y-2 text-sm">
              <div>
                <dt className="text-xs text-slate-500">{t("emergency.expires")}</dt>
                <dd className="break-words font-medium text-slate-900">
                  {formatDateTime(created.expires_at, language)}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">{t("emergency.openLink")}</dt>
                <dd className="break-all">
                  <a
                    href={created.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm font-medium text-arogya-800 underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                  >
                    {created.url}
                  </a>
                </dd>
              </div>
            </dl>
            <p className="mt-3 text-xs text-slate-600">
              {t("emergency.ttlNote")} {t("emergency.keepOpen")}
            </p>
            <p className="mt-2 text-xs text-slate-600">{created.disclaimer}</p>
          </Card>

          <Card>
            <h2 className="text-base font-semibold text-slate-900">{t("emergency.summary")}</h2>
            {summary ? (
              <dl className="mt-3 grid grid-cols-1 gap-3 text-sm">
                <div>
                  <dt className="text-xs text-slate-500">{t("emergency.name")}</dt>
                  <dd className="font-medium text-slate-900">{summary.name}</dd>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <dt className="text-xs text-slate-500">{t("emergency.age")}</dt>
                    <dd className="font-medium text-slate-900">
                      {summary.age ?? t("app.notRecorded")}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-slate-500">{t("emergency.bloodGroup")}</dt>
                    <dd className="font-medium text-slate-900">
                      {summary.blood_group ?? t("app.notRecorded")}
                    </dd>
                  </div>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t("emergency.allergies")}</dt>
                  <dd className="font-medium text-slate-900">
                    {summary.allergies.length > 0
                      ? summary.allergies.join(", ")
                      : t("app.none")}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t("emergency.conditions")}</dt>
                  <dd className="font-medium text-slate-900">
                    {summary.conditions.length > 0
                      ? summary.conditions.map((item) => item.replace(/_/g, " ")).join(", ")
                      : t("app.none")}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t("emergency.medicines")}</dt>
                  <dd className="font-medium text-slate-900">
                    {summary.active_medicines.length > 0 ? (
                      <ul className="list-disc space-y-0.5 pl-4">
                        {summary.active_medicines.map((medicine) => (
                          <li key={medicine.name}>
                            {[medicine.name, medicine.dosage, medicine.frequency]
                              .filter(Boolean)
                              .join(" · ")}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      t("app.none")
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">{t("emergency.contact")}</dt>
                  <dd className="font-medium text-slate-900">
                    {summary.emergency_contact.name || summary.emergency_contact.phone
                      ? [
                          summary.emergency_contact.name,
                          summary.emergency_contact.phone,
                        ]
                          .filter(Boolean)
                          .join(" · ")
                      : t("app.notRecorded")}
                  </dd>
                </div>
              </dl>
            ) : null}
          </Card>
        </div>
      )}
    </div>
  );
}
