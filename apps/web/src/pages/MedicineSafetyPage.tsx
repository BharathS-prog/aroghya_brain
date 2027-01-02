import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import StartProfileCard from "../components/StartProfileCard";
import {
  Button,
  Card,
  CitationDetails,
  EmptyState,
  ErrorState,
  GuidanceNote,
  LoadingState,
  PageHeader,
  SeverityBadge,
} from "../components/ui";
import { errorMessage } from "../lib/api";
import { humanize } from "../lib/format";
import {
  useCreateMedication,
  useDeleteMedication,
  useMemberMedications,
  useMemberSafety,
  useMembers,
  useRunSafetyCheck,
  useUpdateMedication,
} from "../lib/hooks";
import type { Finding, MedicationOut } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

const QUICK_MEDICINES = [
  "Metformin",
  "Amlodipine",
  "Atorvastatin",
  "Telmisartan",
  "Dolo 650",
  "Aspirin",
  "Ibuprofen",
  "Pantoprazole",
  "Thyronorm",
];

const OVERALL_STYLES: Record<string, string> = {
  safe: "border-emerald-300 bg-emerald-50 text-emerald-900",
  caution: "border-amber-300 bg-amber-50 text-amber-900",
  high_risk: "border-red-300 bg-red-50 text-red-900",
};

const FINDING_STYLES: Record<string, string> = {
  critical: "border-red-300 bg-red-50/60",
  high: "border-orange-300 bg-orange-50/60",
  moderate: "border-amber-300 bg-amber-50/60",
  low: "border-sky-300 bg-sky-50/60",
  info: "border-sky-200 bg-sky-50/40",
  none: "border-slate-200 bg-white",
};

function overallKey(level: string): "Safe" | "Caution" | "HighRisk" {
  if (level === "high_risk") {
    return "HighRisk";
  }
  if (level === "caution") {
    return "Caution";
  }
  return "Safe";
}

function memberName(member: { nickname: string | null; display_name: string }): string {
  return member.nickname ? `${member.nickname} (${member.display_name})` : member.display_name;
}

export default function MedicineSafetyPage() {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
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
  const [selectedMemberId, setSelectedMemberId] = useState<string | null>(null);
  const memberId =
    selectedMemberId && members.some((item) => item.id === selectedMemberId)
      ? selectedMemberId
      : (members[0]?.id ?? null);
  const selectedMember = members.find((item) => item.id === memberId) ?? null;

  const medicationsQuery = useMemberMedications(familyId ?? undefined, memberId ?? undefined);
  const safetyQuery = useMemberSafety(familyId ?? undefined, memberId ?? undefined);
  const createMutation = useCreateMedication(familyId ?? undefined, memberId ?? undefined);
  const updateMutation = useUpdateMedication(familyId ?? undefined, memberId ?? undefined);
  const deleteMutation = useDeleteMedication(familyId ?? undefined, memberId ?? undefined);
  const runCheckMutation = useRunSafetyCheck(familyId ?? undefined, memberId ?? undefined);

  const [formName, setFormName] = useState("");
  const [formDosage, setFormDosage] = useState("");
  const [formFrequency, setFormFrequency] = useState("");
  const [formActive, setFormActive] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const resetForm = () => {
    setFormName("");
    setFormDosage("");
    setFormFrequency("");
    setFormActive(true);
    setEditingId(null);
    setFormError(null);
  };

  const resetWorkspaceState = () => {
    setFormName("");
    setFormDosage("");
    setFormFrequency("");
    setFormActive(true);
    setEditingId(null);
    setFormError(null);
    setStatusMessage(null);
    setDeletingId(null);
  };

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
  if (members.length === 0 || !memberId || !selectedMember) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <StartProfileCard familyId={familyId} />
      </div>
    );
  }
  if (medicationsQuery.isLoading || safetyQuery.isLoading) {
    return <LoadingState />;
  }
  if (medicationsQuery.error) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <ErrorState
          error={medicationsQuery.error}
          onRetry={() => void medicationsQuery.refetch()}
        />
      </div>
    );
  }
  if (safetyQuery.error) {
    return (
      <div>
        <PageHeader title={t("safety.title")} />
        <ErrorState error={safetyQuery.error} onRetry={() => void safetyQuery.refetch()} />
      </div>
    );
  }

  const medicines = medicationsQuery.data ?? [];
  const safety = safetyQuery.data;
  const activeCount = safety?.active_medicine_count ??
    medicines.filter((item) => item.is_active).length;

  const findingTitle = (finding: Finding) =>
    (language === "ta" && finding.title_ta) ||
    finding.title ||
    humanize(finding.category);
  const findingDescription = (finding: Finding) =>
    (language === "ta" && finding.description_ta) || finding.description;
  const findingQuestion = (finding: Finding) =>
    (language === "ta" && finding.question_ta) ||
    finding.question ||
    t("safety.questionMissing");

  const appendFrequency = (label: string) => {
    setFormFrequency((current) => {
      if (!current.trim()) {
        return label;
      }
      if (current.toLowerCase().includes(label.toLowerCase())) {
        return current;
      }
      return `${current}, ${label}`;
    });
  };

  const submitMedicine = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setStatusMessage(null);
    const name = formName.trim();
    if (!name) {
      setFormError(t("safety.medicineRequired"));
      return;
    }
    const payload = {
      name,
      dosage: formDosage.trim() || null,
      frequency: formFrequency.trim() || null,
      is_active: formActive,
    };
    try {
      if (editingId) {
        await updateMutation.mutateAsync({ medicationId: editingId, patch: payload });
        setStatusMessage(t("safety.medicineUpdated"));
      } else {
        await createMutation.mutateAsync(payload);
        setStatusMessage(t("safety.medicineAdded"));
      }
      resetForm();
    } catch (caught) {
      setFormError(errorMessage(caught));
    }
  };

  const startEdit = (medicine: MedicationOut) => {
    setEditingId(medicine.id);
    setFormName(medicine.name);
    setFormDosage(medicine.dosage ?? "");
    setFormFrequency(medicine.frequency ?? "");
    setFormActive(medicine.is_active);
    setFormError(null);
    setStatusMessage(null);
  };

  const toggleMedicine = async (medicine: MedicationOut) => {
    setStatusMessage(null);
    try {
      await updateMutation.mutateAsync({
        medicationId: medicine.id,
        patch: { is_active: !medicine.is_active },
      });
    } catch {
      setStatusMessage(t("safety.actionFailed"));
    }
  };

  const deleteMedicine = async (medicine: MedicationOut) => {
    setStatusMessage(null);
    setDeletingId(medicine.id);
    try {
      await deleteMutation.mutateAsync(medicine.id);
      if (editingId === medicine.id) {
        resetForm();
      }
    } catch {
      setStatusMessage(t("safety.actionFailed"));
    } finally {
      setDeletingId(null);
    }
  };

  const runCheck = async () => {
    setStatusMessage(null);
    try {
      await runCheckMutation.mutateAsync();
    } catch {
      setStatusMessage(t("safety.actionFailed"));
    }
  };

  const level = safety?.overall_level ?? "safe";
  const levelKey = overallKey(level);
  const busy =
    createMutation.isPending ||
    updateMutation.isPending ||
    deleteMutation.isPending ||
    runCheckMutation.isPending;

  return (
    <div>
      <PageHeader
        title={t("safety.title")}
        subtitle={`${family.name} · ${t("safety.workspaceSubtitle")}`}
        actions={
          <>
            {families.length > 1 ? (
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <span>{t("nav.family")}</span>
                <select
                  aria-label={t("nav.family")}
                  value={familyId}
                  onChange={(event) => {
                    resetWorkspaceState();
                    selectFamily(event.target.value);
                  }}
                  className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                >
                  {families.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            {members.length > 1 ? (
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <span>{t("safety.memberLabel")}</span>
                <select
                  aria-label={t("safety.memberLabel")}
                  value={memberId}
                  onChange={(event) => {
                    resetWorkspaceState();
                    setSelectedMemberId(event.target.value);
                  }}
                  className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                >
                  {members.map((item) => (
                    <option key={item.id} value={item.id}>
                      {memberName(item)}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <Button
              variant="secondary"
              onClick={() => void runCheck()}
              disabled={busy}
            >
              {runCheckMutation.isPending ? t("safety.runningCheck") : t("safety.runCheck")}
            </Button>
          </>
        }
      />

      <div className="mb-4 space-y-2">
        <GuidanceNote />
        {safety?.review_notice ? (
          <div
            role="note"
            className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          >
            {t("common.unreviewedNotice")}
            {safety.unreviewed_items?.length ? ` (${safety.unreviewed_items.length})` : ""}
          </div>
        ) : null}
      </div>

      {safety ? (
        <section aria-labelledby="safety-overall" className="mb-6 space-y-3">
          <h2 id="safety-overall" className="text-base font-semibold text-slate-900">
            {t("safety.memberSafetyTitle")} · {selectedMember.display_name}
          </h2>
          <div
            className={`rounded-2xl border p-4 ${OVERALL_STYLES[level] ?? OVERALL_STYLES.safe}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-base font-semibold">
                {t(`safety.overall${levelKey}`)}
              </p>
              <p className="text-xs font-medium">
                {t("safety.activeCount", {
                  active: activeCount,
                  total: medicines.length,
                })}
              </p>
            </div>
            <p className="mt-1 text-sm">{t(`safety.overall${levelKey}Hint`)}</p>
          </div>

          {safety.findings.length === 0 ? (
            <EmptyState title={t("safety.noFindingsMember")} />
          ) : (
            <ul className="space-y-3">
              {safety.findings.map((finding, index) => (
                <li key={`${finding.category}-${finding.title ?? index}-${index}`}>
                  <Card className={FINDING_STYLES[finding.severity] ?? FINDING_STYLES.none}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-semibold text-slate-900">
                          {findingTitle(finding)}
                        </h3>
                        <p className="mt-0.5 text-xs text-slate-600">
                          {[finding.member_name, ...finding.medicine_names]
                            .filter(Boolean)
                            .join(" · ")}
                        </p>
                      </div>
                      <SeverityBadge severity={finding.severity} />
                    </div>
                    <p className="mt-2 text-sm text-slate-800">{findingDescription(finding)}</p>
                    <div className="mt-3 rounded-lg border border-arogya-200 bg-arogya-50 p-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-arogya-800">
                        {t("safety.questionsToAsk")}
                      </p>
                      <p className="mt-1 text-sm text-slate-900">{findingQuestion(finding)}</p>
                    </div>
                    <CitationDetails citations={finding.citations} />
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-base font-semibold text-slate-900">
            {editingId ? t("safety.editMedicine") : t("safety.addMedicine")}
          </h2>
          <p className="mt-0.5 text-xs text-slate-600">{t("safety.quickAdd")}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {QUICK_MEDICINES.map((quickName) => (
              <button
                key={quickName}
                type="button"
                onClick={() => setFormName(quickName)}
                className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
              >
                {quickName}
              </button>
            ))}
          </div>

          <form onSubmit={(event) => void submitMedicine(event)} className="mt-4 space-y-3">
            <div>
              <label htmlFor="medicine-name" className="text-sm font-medium text-slate-800">
                {t("safety.medicineName")}
              </label>
              <input
                id="medicine-name"
                type="text"
                value={formName}
                onChange={(event) => setFormName(event.target.value)}
                placeholder={t("safety.medicineNamePlaceholder")}
                maxLength={160}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="medicine-dose" className="text-sm font-medium text-slate-800">
                  {t("safety.dose")}
                </label>
                <input
                  id="medicine-dose"
                  type="text"
                  value={formDosage}
                  onChange={(event) => setFormDosage(event.target.value)}
                  placeholder={t("safety.dosePlaceholder")}
                  maxLength={120}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                />
              </div>
              <div>
                <label htmlFor="medicine-status" className="text-sm font-medium text-slate-800">
                  {t("safety.status")}
                </label>
                <select
                  id="medicine-status"
                  value={formActive ? "active" : "stopped"}
                  onChange={(event) => setFormActive(event.target.value === "active")}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                >
                  <option value="active">{t("safety.active")}</option>
                  <option value="stopped">{t("safety.stopped")}</option>
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="medicine-frequency" className="text-sm font-medium text-slate-800">
                {t("safety.frequencyTiming")}
              </label>
              <input
                id="medicine-frequency"
                type="text"
                value={formFrequency}
                onChange={(event) => setFormFrequency(event.target.value)}
                placeholder={t("safety.frequencyPlaceholder")}
                maxLength={200}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
              <div className="mt-2 flex flex-wrap gap-1.5">
                {[
                  ["morning", t("safety.timingMorning")],
                  ["night", t("safety.timingNight")],
                  ["before", t("safety.timingBeforeFood")],
                  ["after", t("safety.timingAfterFood")],
                ].map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => appendFrequency(label)}
                    className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
                  >
                    + {label}
                  </button>
                ))}
              </div>
            </div>

            {formError ? (
              <p
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900"
              >
                {formError}
              </p>
            ) : null}

            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>
                {createMutation.isPending
                  ? t("safety.adding")
                  : updateMutation.isPending
                    ? t("safety.savingMedicine")
                    : editingId
                      ? t("safety.saveMedicine")
                      : t("safety.addButton")}
              </Button>
              {editingId ? (
                <Button variant="secondary" onClick={resetForm}>
                  {t("safety.cancelEdit")}
                </Button>
              ) : null}
            </div>
          </form>
        </Card>

        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-900">
              {t("safety.activeMedicines")}
            </h2>
            <span className="text-xs text-slate-600">
              {t("safety.activeCount", { active: activeCount, total: medicines.length })}
            </span>
          </div>
          {medicines.length === 0 ? (
            <div className="mt-3">
              <EmptyState title={t("safety.noMedicinesMember")} />
            </div>
          ) : (
            <ul className="mt-3 space-y-2">
              {medicines.map((medicine) => (
                <li
                  key={medicine.id}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium text-slate-900">{medicine.name}</p>
                      <p className="text-xs text-slate-600">
                        {[medicine.dosage, medicine.frequency].filter(Boolean).join(" · ") ||
                          t("app.notRecorded")}
                      </p>
                    </div>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-xs font-medium ${
                        medicine.is_active
                          ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                          : "border-slate-300 bg-slate-100 text-slate-700"
                      }`}
                    >
                      {medicine.is_active ? t("safety.active") : t("safety.stopped")}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => startEdit(medicine)}
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
                    >
                      {t("safety.edit")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void toggleMedicine(medicine)}
                      disabled={busy}
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500 disabled:opacity-60"
                    >
                      {medicine.is_active ? t("safety.stopMedicine") : t("safety.startMedicine")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteMedicine(medicine)}
                      disabled={busy && deletingId === medicine.id}
                      className="rounded-lg border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-800 hover:bg-red-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600 disabled:opacity-60"
                    >
                      {deletingId === medicine.id
                        ? t("safety.deletingMedicine")
                        : t("safety.delete")}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {statusMessage ? (
        <p role="status" className="mt-4 rounded-xl border border-slate-200 bg-white p-3 text-sm text-slate-800">
          {statusMessage}
        </p>
      ) : null}

      {safety ? <p className="mt-4 text-xs text-slate-600">{t("safety.disclaimer")}</p> : null}
      <p className="mt-1 text-xs text-slate-600">{safety?.disclaimer ?? t("common.guidance")}</p>
    </div>
  );
}
