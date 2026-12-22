import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Button, Card, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { apiFetch, errorMessage } from "../lib/api";
import { useFamilies, useMembers, useProfile, useUpdateProfile } from "../lib/hooks";
import type { MemberOut } from "../lib/types";

export default function OnboardingPage() {
  const { t } = useTranslation();
  const profileQuery = useProfile();
  const updateProfile = useUpdateProfile();
  const familiesQuery = useFamilies();
  const familyId = familiesQuery.data?.[0]?.id;
  const membersQuery = useMembers(familyId);
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [relation, setRelation] = useState("self");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (profileQuery.isLoading || familiesQuery.isLoading) {
    return <LoadingState />;
  }
  if (profileQuery.error) {
    return <ErrorState error={profileQuery.error} onRetry={() => void profileQuery.refetch()} />;
  }
  if (familiesQuery.error) {
    return <ErrorState error={familiesQuery.error} onRetry={() => void familiesQuery.refetch()} />;
  }

  const step = profileQuery.data?.onboarding_step ?? 0;
  const complete = profileQuery.data?.onboarding_complete ?? false;
  const members: MemberOut[] = membersQuery.data ?? [];

  const goToStep = async (next: number) => {
    setError(null);
    try {
      await updateProfile.mutateAsync({ onboarding_step: next });
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  const addMember = async (event: FormEvent) => {
    event.preventDefault();
    if (!familyId || !name.trim()) return;
    setError(null);
    setBusy(true);
    try {
      await apiFetch(`/api/v1/families/${familyId}/members`, {
        method: "POST",
        body: { display_name: name.trim(), relation },
      });
      setName("");
      await queryClient.invalidateQueries({ queryKey: ["members", familyId] });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  const finish = async () => {
    setError(null);
    try {
      await updateProfile.mutateAsync({ onboarding_step: 3, onboarding_complete: true });
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  return (
    <div>
      <PageHeader title={t("onboarding.title")} subtitle={t("onboarding.subtitle")} />
      <ol className="mb-4 grid gap-2 text-sm sm:grid-cols-3">
        {[0, 1, 2].map((index) => (
          <li
            key={index}
            aria-current={step === index ? "step" : undefined}
            className={`rounded-xl border p-3 ${
              step === index
                ? "border-arogya-500 bg-arogya-50 font-semibold text-arogya-900"
                : "border-slate-200 bg-white text-slate-700"
            }`}
          >
            {index + 1}. {t(`onboarding.steps.${index}`)}
          </li>
        ))}
      </ol>

      {error ? (
        <p role="alert" className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
          {error}
        </p>
      ) : null}

      {complete && step >= 3 ? (
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("onboarding.doneTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("onboarding.doneBody")}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link
              to="/upload"
              className="rounded-lg bg-arogya-700 px-3 py-2 text-sm font-semibold text-white hover:bg-arogya-800"
            >
              {t("upload.title")}
            </Link>
            <Link
              to="/"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("nav.home")}
            </Link>
          </div>
        </Card>
      ) : null}

      {!complete && step === 0 ? (
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("onboarding.step1Title")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("onboarding.step1Body")}</p>
          <ul className="mt-3 space-y-2">
            {members.map((member) => (
              <li key={member.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-sm">
                <span className="font-medium text-slate-900">{member.display_name}</span>
                {member.relation ? ` · ${member.relation}` : ""}
              </li>
            ))}
          </ul>
          <form onSubmit={(event) => void addMember(event)} className="mt-4 grid gap-2 sm:grid-cols-[1fr_auto_auto] sm:items-end">
            <label className="text-xs font-medium text-slate-700">
              {t("onboarding.memberName")}
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </label>
            <label className="text-xs font-medium text-slate-700">
              {t("onboarding.relation")}
              <input
                value={relation}
                onChange={(event) => setRelation(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </label>
            <Button type="submit" disabled={busy || !name.trim()}>
              {t("onboarding.addMember")}
            </Button>
          </form>
          <div className="mt-4">
            <Button onClick={() => void goToStep(1)} disabled={updateProfile.isPending}>
              {t("onboarding.next")}
            </Button>
          </div>
        </Card>
      ) : null}

      {!complete && step === 1 ? (
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("onboarding.step2Title")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("onboarding.step2Body")}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link
              to="/upload"
              className="rounded-lg bg-arogya-700 px-3 py-2 text-sm font-semibold text-white hover:bg-arogya-800"
            >
              {t("onboarding.uploadNow")}
            </Link>
            <Button variant="secondary" onClick={() => void goToStep(2)} disabled={updateProfile.isPending}>
              {t("onboarding.next")}
            </Button>
          </div>
        </Card>
      ) : null}

      {!complete && step >= 2 ? (
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("onboarding.step3Title")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("onboarding.step3Body")}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button onClick={() => void finish()} disabled={updateProfile.isPending}>
              {t("onboarding.finish")}
            </Button>
            <Link
              to="/upload"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {t("upload.title")}
            </Link>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
