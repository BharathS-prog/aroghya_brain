import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import {
  Button,
  Card,
  CitationDetails,
  EmptyState,
  ErrorState,
  GuidanceNote,
  LoadingState,
  PageHeader,
} from "../components/ui";
import { apiFetch } from "../lib/api";
import { memberLabel } from "../lib/format";
import { useCarePlan, useMember, useMemberReminders } from "../lib/hooks";
import type { CarePlanResponse } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

export default function CarePlanPage() {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
  const { memberId } = useParams();
  const { familyId, isLoading: familyLoading, error: familyError } = useFamilySelection();
  const memberQuery = useMember(familyId ?? undefined, memberId);
  const remindersQuery = useMemberReminders(familyId ?? undefined, memberId);
  const carePlanMutation = useCarePlan(familyId ?? undefined, memberId);
  const [plan, setPlan] = useState<CarePlanResponse | null>(null);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const [optOutError, setOptOutError] = useState<string | null>(null);

  const toggleReminderOptOut = async (reminderId: string, optedOut: boolean) => {
    if (!familyId || !memberId) return;
    setOptOutError(null);
    try {
      await apiFetch(
        `/api/v1/families/${familyId}/members/${memberId}/reminders/${reminderId}`,
        { method: "PATCH", body: { opted_out: optedOut } },
      );
      await remindersQuery.refetch();
    } catch {
      setOptOutError(t("care.optOutError"));
    }
  };

  if (familyLoading || memberQuery.isLoading) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (memberQuery.error) {
    return <ErrorState error={memberQuery.error} onRetry={() => void memberQuery.refetch()} />;
  }
  if (!memberQuery.data || !familyId || !memberId) {
    return <EmptyState title={t("app.notFound")} />;
  }
  const member = memberQuery.data;

  const createPlan = async () => {
    setCopyStatus(null);
    try {
      const result = await carePlanMutation.mutateAsync(language);
      setPlan(result);
    } catch {
      // The mutation error is rendered below.
    }
  };

  const copyQuestions = async () => {
    if (!plan) {
      return;
    }
    const text = plan.doctor_questions
      .map((question, index) => `${index + 1}. ${question.text}`)
      .join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopyStatus(t("care.copied"));
    } catch {
      setCopyStatus(t("care.copyFailed"));
    }
  };

  const storedReminders = remindersQuery.data ?? [];
  const planReminders = plan?.medicine_reminders ?? [];

  return (
    <div>
      <PageHeader
        title={`${t("care.title")} · ${memberLabel(member)}`}
        subtitle={t("care.subtitle")}
        actions={
          <>
            <Link
              to={`/members/${member.id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("review.backToMember")}
            </Link>
            <Button onClick={() => void createPlan()} disabled={carePlanMutation.isPending}>
              {carePlanMutation.isPending
                ? t("care.creating")
                : plan
                  ? t("care.recreate")
                  : t("care.create")}
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-col gap-2">
        <GuidanceNote />
        <p className="text-xs text-slate-600">{t("care.languageNote")}</p>
      </div>

      {carePlanMutation.error ? (
        <div className="mb-4">
          <ErrorState error={carePlanMutation.error} />
        </div>
      ) : null}

      {!plan && !carePlanMutation.isPending ? (
        <EmptyState title={t("care.create")} hint={t("care.subtitle")} />
      ) : null}

      {plan ? (
        <div className="space-y-4 print:space-y-2">
          {plan.review_notice ? (
            <div
              role="note"
              className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
            >
              {t("common.unreviewedNotice")}
              {plan.unreviewed_items?.length
                ? ` (${plan.unreviewed_items.length})`
                : ""}
            </div>
          ) : null}
          <Card>
            <h2 className="text-base font-semibold text-slate-900">{t("care.explanation")}</h2>
            <ul className="mt-3 space-y-3">
              {plan.simple_explanation.map((statement, index) => (
                <li key={index} className="text-sm text-slate-800">
                  <p>{statement.text}</p>
                  <CitationDetails citations={statement.citations} />
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <h2 className="text-base font-semibold text-slate-900">{t("care.suggestedTests")}</h2>
            {plan.suggested_tests.length === 0 ? (
              <p className="mt-2 text-sm text-slate-600">{t("care.noTests")}</p>
            ) : (
              <ul className="mt-3 space-y-3">
                {plan.suggested_tests.map((test) => (
                  <li key={`${test.rule_id}-${test.name}`} className="text-sm text-slate-800">
                    <p className="font-medium text-slate-900">{test.name}</p>
                    <p className="text-xs text-slate-600">{test.timing}</p>
                    <p className="mt-1">{test.reason}</p>
                    <CitationDetails citations={test.citations} />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">{t("care.questions")}</h2>
              <div className="flex flex-wrap gap-2 print:hidden">
                <Button variant="secondary" onClick={() => void copyQuestions()}>
                  {t("care.copyQuestions")}
                </Button>
                <Button variant="secondary" onClick={() => window.print()}>
                  {t("care.print")}
                </Button>
              </div>
            </div>
            {copyStatus ? (
              <p role="status" className="mt-2 text-xs text-slate-700">
                {copyStatus}
              </p>
            ) : null}
            <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm text-slate-800">
              {plan.doctor_questions.map((question, index) => (
                <li key={index}>
                  <p>{question.text}</p>
                  <CitationDetails citations={question.citations} />
                </li>
              ))}
            </ol>
          </Card>

          <Card>
            <h2 className="text-base font-semibold text-slate-900">{t("care.reminders")}</h2>
            {planReminders.length === 0 ? (
              <p className="mt-2 text-sm text-slate-600">{t("care.noReminders")}</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {planReminders.map((reminder) => (
                  <li
                    key={reminder.title}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm"
                  >
                    <p className="font-medium text-slate-900">{reminder.title}</p>
                    <p className="text-xs text-slate-600">{reminder.instructions}</p>
                    <p className="mt-1 text-xs text-slate-700">
                      {t("care.schedule")}:{" "}
                      {reminder.is_as_needed
                        ? t("care.asNeeded")
                        : reminder.times.length > 0
                          ? reminder.times.join(", ")
                          : reminder.schedule_description}
                    </p>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-xs text-slate-600">{plan.disclaimer}</p>
          </Card>
        </div>
      ) : null}

      <Card className="mt-4">
        <h2 className="text-base font-semibold text-slate-900">{t("care.storedReminders")}</h2>
        {remindersQuery.isLoading ? (
          <div className="mt-2">
            <LoadingState />
          </div>
        ) : remindersQuery.error ? (
          <div className="mt-2">
            <ErrorState
              error={remindersQuery.error}
              onRetry={() => void remindersQuery.refetch()}
            />
          </div>
        ) : storedReminders.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">{t("care.noStoredReminders")}</p>
        ) : (
          <>
            {optOutError ? (
              <p role="alert" className="mt-2 text-sm text-red-800">
                {optOutError}
              </p>
            ) : null}
            <ul className="mt-3 space-y-2">
              {storedReminders.map((reminder) => (
                <li
                  key={reminder.id}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-medium text-slate-900">{reminder.title}</p>
                      <p className="text-xs text-slate-600">
                        {reminder.schedule_description ?? reminder.schedule_cron}
                      </p>
                    </div>
                    <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
                      <input
                        type="checkbox"
                        checked={Boolean(reminder.opted_out)}
                        onChange={(event) =>
                          void toggleReminderOptOut(reminder.id, event.target.checked)
                        }
                        className="h-4 w-4 rounded border-slate-300"
                      />
                      {t("care.optOut")}
                    </label>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}
