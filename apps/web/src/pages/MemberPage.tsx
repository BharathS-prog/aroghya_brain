import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import MemberEditModal from "../components/MemberEditModal";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  StatusBadge,
} from "../components/ui";
import { calcAge, formatDate, humanize, memberLabel } from "../lib/format";
import { useMember, useMemberDocuments } from "../lib/hooks";
import { useFamilySelection } from "../lib/useFamily";

export default function MemberPage() {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
  const { memberId } = useParams();
  const { familyId, isLoading: familyLoading, error: familyError } = useFamilySelection();
  const memberQuery = useMember(familyId ?? undefined, memberId);
  const documentsQuery = useMemberDocuments(familyId ?? undefined, memberId);
  const [editing, setEditing] = useState(false);

  if (familyLoading || memberQuery.isLoading) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (memberQuery.error) {
    return <ErrorState error={memberQuery.error} onRetry={() => void memberQuery.refetch()} />;
  }
  if (!memberQuery.data) {
    return <EmptyState title={t("app.notFound")} />;
  }
  const member = memberQuery.data;
  const age = calcAge(member.date_of_birth);
  const documents = documentsQuery.data ?? [];

  return (
    <div>
      <PageHeader
        title={memberLabel(member)}
        subtitle={[
          t(`member.${member.relation}`, { defaultValue: member.relation }),
          age !== null ? `${age} ${t("home.years")}` : null,
        ]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setEditing(true)}>
              {t("member.editProfile")}
            </Button>
            <Link
              to={`/members/${member.id}/trends`}
              className="rounded-lg bg-arogya-700 px-3 py-2 text-sm font-medium text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
            >
              {t("member.viewTrends")}
            </Link>
            <Link
              to={`/members/${member.id}/care-plan`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("member.openCarePlan")}
            </Link>
            <Link
              to={`/members/${member.id}/emergency`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("member.openEmergency")}
            </Link>
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">{t("member.bloodGroup")}</dt>
              <dd className="font-medium text-slate-900">{member.blood_group ?? t("app.notRecorded")}</dd>
            </div>
            <div>
              <dt className="text-slate-500">{t("member.gender")}</dt>
              <dd className="font-medium text-slate-900">{member.gender ?? t("app.notRecorded")}</dd>
            </div>
            <div>
              <dt className="text-slate-500">{t("member.preferredLanguage")}</dt>
              <dd className="font-medium text-slate-900">
                {member.preferred_language === "ta" ? "தமிழ்" : "English"}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">{t("member.conditionsLabel")}</dt>
              <dd className="font-medium text-slate-900">
                {member.conditions.length > 0
                  ? member.conditions.map(humanize).join(", ")
                  : t("app.none")}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">{t("member.allergiesLabel")}</dt>
              <dd className="font-medium text-slate-900">
                {member.allergies.length > 0
                  ? member.allergies.map(humanize).join(", ")
                  : t("app.none")}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-slate-500">{t("member.emergencyContact")}</dt>
              <dd className="font-medium text-slate-900">
                {member.emergency_contact_name || member.emergency_contact_phone
                  ? [member.emergency_contact_name, member.emergency_contact_phone]
                      .filter(Boolean)
                      .join(" · ")
                  : t("app.notRecorded")}
              </dd>
            </div>
            {member.date_of_birth ? (
              <div>
                <dt className="text-slate-500">{t("member.dateOfBirth")}</dt>
                <dd className="font-medium text-slate-900">
                  {formatDate(member.date_of_birth, language)}
                </dd>
              </div>
            ) : null}
          </dl>
          <p className="mt-3 rounded-lg border border-sky-200 bg-sky-50 p-2 text-xs text-sky-900">
            {t("member.syncNote")}
          </p>
        </Card>

        <Card>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-900">{t("member.documents")}</h2>
            <Link
              to={`/upload?member=${member.id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("member.uploadReport")}
            </Link>
          </div>
          {documentsQuery.isLoading ? (
            <div className="mt-3">
              <LoadingState />
            </div>
          ) : documentsQuery.error ? (
            <div className="mt-3">
              <ErrorState
                error={documentsQuery.error}
                onRetry={() => void documentsQuery.refetch()}
              />
            </div>
          ) : documents.length === 0 ? (
            <div className="mt-3">
              <EmptyState title={t("member.noDocuments")} />
            </div>
          ) : (
            <ul className="mt-3 space-y-2">
              {documents.map((document) => (
                <li
                  key={document.id}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium text-slate-900">{document.title}</p>
                      <p className="text-xs text-slate-600">
                        {humanize(document.doc_type)}
                        {document.doc_date ? ` · ${formatDate(document.doc_date, language)}` : ""}
                      </p>
                    </div>
                    <StatusBadge status={document.status} />
                  </div>
                  <div className="mt-2">
                    <Link
                      to={`/documents/${document.id}/review`}
                      className="text-sm font-medium text-arogya-800 underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                    >
                      {t("member.review")}
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <p className="mt-5 text-xs text-slate-600">
        <Link to="/" className="text-arogya-800 hover:underline">
          ← {t("nav.home")}
        </Link>
      </p>

      {editing && familyId ? (
        <MemberEditModal
          familyId={familyId}
          member={member}
          onClose={() => setEditing(false)}
        />
      ) : null}
    </div>
  );
}
