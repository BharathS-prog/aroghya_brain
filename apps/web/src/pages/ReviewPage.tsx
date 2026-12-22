import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import CriticalValueBanner, { isCriticalFlag } from "../components/CriticalValueBanner";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  FlagBadge,
  GuidanceNote,
  LoadingState,
  PageHeader,
  StatusBadge,
  errorText,
} from "../components/ui";
import { apiFetch, errorMessage } from "../lib/api";
import { useExtraction, useReviewExtraction, useSubmitFeedback } from "../lib/hooks";
import type { LabResultOut, MedicationOut } from "../lib/types";

interface LabDraft {
  test_name: string;
  value_numeric: string;
  value_text: string;
  unit: string;
  reference_low: string;
  reference_high: string;
  measured_at: string;
}

interface MedDraft {
  name: string;
  dosage: string;
  frequency: string;
  route: string;
  purpose: string;
  is_active: boolean;
}

function labDraftFrom(row: LabResultOut): LabDraft {
  return {
    test_name: row.test_name,
    value_numeric: row.value_numeric === null ? "" : String(row.value_numeric),
    value_text: row.value_text ?? "",
    unit: row.unit ?? "",
    reference_low: row.reference_low === null ? "" : String(row.reference_low),
    reference_high: row.reference_high === null ? "" : String(row.reference_high),
    measured_at: row.measured_at ? row.measured_at.slice(0, 10) : "",
  };
}

function medDraftFrom(row: MedicationOut): MedDraft {
  return {
    name: row.name,
    dosage: row.dosage ?? "",
    frequency: row.frequency ?? "",
    route: row.route ?? "oral",
    purpose: row.purpose ?? "",
    is_active: row.is_active,
  };
}

function parseNumber(value: string): { ok: true; value: number | null } | { ok: false } {
  const trimmed = value.trim();
  if (!trimmed) {
    return { ok: true, value: null };
  }
  const number = Number(trimmed);
  if (!Number.isFinite(number)) {
    return { ok: false };
  }
  return { ok: true, value: number };
}

function textOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600";

function CorrectnessFeedback({
  targetType,
  field,
}: {
  targetType: "lab_value" | "lab_flag" | "medicine" | "finding";
  field: "value" | "flag" | "name" | "dosage" | "frequency";
}) {
  const { t } = useTranslation();
  const feedback = useSubmitFeedback();
  const [state, setState] = useState<"idle" | "input" | "done">("idle");
  const [correction, setCorrection] = useState("");
  const [error, setError] = useState<string | null>(null);

  const send = async (isCorrect: boolean) => {
    setError(null);
    const trimmed = correction.trim();
    if (!isCorrect && !trimmed) {
      setError(t("review.correctionRequired"));
      return;
    }
    try {
      await feedback.mutateAsync({
        target_type: targetType,
        field,
        is_correct: isCorrect,
        corrected_value: isCorrect ? null : trimmed,
      });
      setState("done");
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  if (state === "done") {
    return <p role="status" className="mt-2 text-xs text-emerald-800">{t("review.feedbackThanks")}</p>;
  }
  return (
    <div className="mt-2 border-t border-slate-200 pt-2">
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
        <span className="font-medium">{t("review.wasCorrect")}</span>
        <button
          type="button"
          disabled={feedback.isPending}
          onClick={() => void send(true)}
          className="rounded-md border border-slate-300 bg-white px-2 py-1 font-medium text-slate-800 hover:bg-slate-100"
        >
          {t("review.yes")}
        </button>
        <button
          type="button"
          disabled={feedback.isPending}
          onClick={() => setState("input")}
          className="rounded-md border border-slate-300 bg-white px-2 py-1 font-medium text-slate-800 hover:bg-slate-100"
        >
          {t("review.no")}
        </button>
      </div>
      {state === "input" ? (
        <div className="mt-2 flex flex-col gap-2 sm:flex-row">
          <input
            value={correction}
            onChange={(event) => setCorrection(event.target.value)}
            aria-label={t("review.correctionLabel")}
            placeholder={t("review.correctionPlaceholder")}
            className="flex-1 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
          />
          <button
            type="button"
            disabled={feedback.isPending}
            onClick={() => void send(false)}
            className="rounded-lg bg-arogya-700 px-2 py-1.5 text-xs font-semibold text-white hover:bg-arogya-800"
          >
            {feedback.isPending ? t("review.sending") : t("review.sendCorrection")}
          </button>
        </div>
      ) : null}
      {error ? <p role="alert" className="mt-1 text-xs text-red-800">{error}</p> : null}
      <p className="mt-1 text-[11px] text-slate-500">{t("review.feedbackPrivacy")}</p>
    </div>
  );
}

export default function ReviewPage() {
  const { t } = useTranslation();
  const { documentId } = useParams();
  const queryClient = useQueryClient();
  const extractionQuery = useExtraction(documentId);
  const reviewMutation = useReviewExtraction(documentId);

  const [labEdits, setLabEdits] = useState<Record<string, Partial<LabDraft>>>({});
  const [medEdits, setMedEdits] = useState<Record<string, Partial<MedDraft>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState<unknown>(null);

  const signedUrlQuery = useQuery({
    queryKey: ["documents", documentId, "signed-url"],
    enabled: Boolean(documentId),
    queryFn: () =>
      apiFetch<{ url: string; expires_in: number }>(
        `/api/v1/documents/${documentId}/signed-url`,
      ),
    retry: false,
  });

  if (extractionQuery.isLoading) {
    return <LoadingState />;
  }
  if (extractionQuery.error) {
    return (
      <ErrorState error={extractionQuery.error} onRetry={() => void extractionQuery.refetch()} />
    );
  }
  if (!extractionQuery.data) {
    return <EmptyState title={t("app.notFound")} />;
  }

  const extraction = extractionQuery.data;
  const { document, lab_results: labRows, medications: medRows } = extraction;
  const lowConfidence =
    document.status === "needs_confirmation" ||
    (document.ocr_confidence !== null && document.ocr_confidence < 0.6);

  const updateLab = (id: string, patch: Partial<LabDraft>) => {
    setLabEdits((previous) => ({ ...previous, [id]: { ...(previous[id] ?? {}), ...patch } }));
  };
  const updateMed = (id: string, patch: Partial<MedDraft>) => {
    setMedEdits((previous) => ({ ...previous, [id]: { ...(previous[id] ?? {}), ...patch } }));
  };

  const buildPayload = (): {
    lab_results: Record<string, unknown>[];
    medications: Record<string, unknown>[];
  } | null => {
    const labPayload: Record<string, unknown>[] = [];
    for (const row of labRows) {
      const original = labDraftFrom(row);
      const draft: LabDraft = { ...original, ...(labEdits[row.id] ?? {}) };
      const changed = (Object.keys(original) as Array<keyof LabDraft>).some(
        (key) => draft[key] !== original[key],
      );
      if (!changed) {
        continue;
      }
      const numeric = parseNumber(draft.value_numeric);
      const low = parseNumber(draft.reference_low);
      const high = parseNumber(draft.reference_high);
      if (!numeric.ok || !low.ok || !high.ok) {
        setFormError(t("errors.VALIDATION_ERROR"));
        return null;
      }
      labPayload.push({
        id: row.id,
        test_name: draft.test_name.trim(),
        value_numeric: numeric.value,
        value_text: textOrNull(draft.value_text),
        unit: textOrNull(draft.unit),
        reference_low: low.value,
        reference_high: high.value,
        measured_at: draft.measured_at.trim() || null,
      });
    }

    const medPayload: Record<string, unknown>[] = [];
    for (const row of medRows) {
      const original = medDraftFrom(row);
      const draft: MedDraft = { ...original, ...(medEdits[row.id] ?? {}) };
      const changed = (Object.keys(original) as Array<keyof MedDraft>).some(
        (key) => draft[key] !== original[key],
      );
      if (!changed) {
        continue;
      }
      if (!draft.name.trim()) {
        setFormError(t("errors.VALIDATION_ERROR"));
        return null;
      }
      medPayload.push({
        id: row.id,
        name: draft.name.trim(),
        dosage: textOrNull(draft.dosage),
        frequency: textOrNull(draft.frequency),
        route: textOrNull(draft.route),
        purpose: textOrNull(draft.purpose),
        is_active: draft.is_active,
      });
    }
    return { lab_results: labPayload, medications: medPayload };
  };

  const submitReview = async (confirm: boolean) => {
    setFormError(null);
    setSuccessMessage(null);
    const payload = buildPayload();
    if (!payload) {
      return;
    }
    try {
      await reviewMutation.mutateAsync({ confirm, ...payload });
      setLabEdits({});
      setMedEdits({});
      setSuccessMessage(confirm ? t("review.confirmedMessage") : t("review.saved"));
    } catch (caught) {
      setFormError(errorMessage(caught));
    }
  };

  const runExtract = async () => {
    setExtractError(null);
    setExtracting(true);
    try {
      await apiFetch(`/api/v1/documents/${documentId}/extract`, { method: "POST" });
      await queryClient.invalidateQueries({ queryKey: ["documents", documentId, "extraction"] });
      setLabEdits({});
      setMedEdits({});
      setSuccessMessage(t("review.extractedNow"));
    } catch (caught) {
      setExtractError(caught);
    } finally {
      setExtracting(false);
    }
  };

  const hasRows = labRows.length > 0 || medRows.length > 0;
  const hasCritical = labRows.some((row) => isCriticalFlag(row.flag));
  const signedUrl = signedUrlQuery.data?.url;
  const isImage = (document.mime_type ?? "").startsWith("image/");
  const isPdf =
    document.mime_type === "application/pdf" ||
    (document.file_name ?? "").toLowerCase().endsWith(".pdf");

  return (
    <div>
      <PageHeader
        title={t("review.title")}
        subtitle={document.title}
        actions={
          <>
            <StatusBadge status={document.status} />
            <Link
              to="/support?report=wrong"
              className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-600"
            >
              {t("support.reportButton")}
            </Link>
            <Link
              to={`/members/${document.member_id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              {t("review.backToMember")}
            </Link>
          </>
        }
      />

      <div className="mb-4">
        <GuidanceNote />
      </div>

      {hasCritical ? <CriticalValueBanner /> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-base font-semibold text-slate-900">{t("review.original")}</h2>
          {signedUrlQuery.isLoading ? (
            <div className="mt-3">
              <LoadingState />
            </div>
          ) : signedUrl ? (
            <div className="mt-3 space-y-2">
              <a
                href={signedUrl}
                target="_blank"
                rel="noreferrer"
                className="text-sm font-medium text-arogya-800 underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                {t("review.originalLink")}
              </a>
              {isImage ? (
                <img
                  src={signedUrl}
                  alt={document.title}
                  className="max-h-[28rem] w-full rounded-lg border border-slate-200 object-contain"
                />
              ) : isPdf ? (
                <iframe
                  title={document.title}
                  src={signedUrl}
                  className="h-[28rem] w-full rounded-lg border border-slate-200"
                />
              ) : null}
              {document.ocr_text ? (
                <details className="text-xs text-slate-700">
                  <summary className="cursor-pointer font-medium text-arogya-800">
                    OCR text
                  </summary>
                  <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-2 text-xs">
                    {document.ocr_text}
                  </pre>
                </details>
              ) : null}
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-600">{t("review.originalUnavailable")}</p>
          )}
        </Card>

        <div className="space-y-4">
          {lowConfidence && hasRows ? (
            <p
              role="note"
              className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
            >
              {t("review.lowConfidence")}
            </p>
          ) : null}

          {!hasRows ? (
            <Card>
              <EmptyState title={t("review.noRows")} />
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button onClick={() => void runExtract()} disabled={extracting}>
                  {extracting ? t("review.extracting") : t("review.extract")}
                </Button>
                <Link
                  to={`/upload?member=${document.member_id}`}
                  className="text-sm text-arogya-800 hover:underline"
                >
                  {t("member.uploadReport")}
                </Link>
              </div>
              {extractError ? (
                <div className="mt-3">
                  <ErrorState error={extractError} />
                </div>
              ) : null}
            </Card>
          ) : null}

          {labRows.length > 0 ? (
            <Card>
              <h2 className="text-base font-semibold text-slate-900">{t("review.labValues")}</h2>
              <ul className="mt-3 space-y-3">
                {labRows.map((row) => {
                  const draft: LabDraft = { ...labDraftFrom(row), ...(labEdits[row.id] ?? {}) };
                  const highlight = lowConfidence && !row.confirmed_by_user;
                  return (
                    <li
                      key={row.id}
                      className={`rounded-xl border p-3 ${
                        highlight ? "border-amber-400 bg-amber-50" : "border-slate-200 bg-slate-50"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <FlagBadge flag={row.flag} />
                          {highlight ? (
                            <span className="rounded-full border border-amber-400 bg-white px-2 py-0.5 text-xs font-medium text-amber-900">
                              {t("review.checkValue")}
                            </span>
                          ) : null}
                        </div>
                        <span className="text-xs text-slate-600">
                          {row.confirmed_by_user ? t("review.confirmed") : t("review.unconfirmed")}
                        </span>
                      </div>
                      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.testName")}
                          <input
                            value={draft.test_name}
                            onChange={(event) =>
                              updateLab(row.id, { test_name: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.value")}
                          <input
                            inputMode="decimal"
                            value={draft.value_numeric}
                            onChange={(event) =>
                              updateLab(row.id, { value_numeric: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.unit")}
                          <input
                            value={draft.unit}
                            onChange={(event) => updateLab(row.id, { unit: event.target.value })}
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.measuredAt")}
                          <input
                            type="date"
                            value={draft.measured_at}
                            onChange={(event) =>
                              updateLab(row.id, { measured_at: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.referenceLow")}
                          <input
                            inputMode="decimal"
                            value={draft.reference_low}
                            onChange={(event) =>
                              updateLab(row.id, { reference_low: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.referenceHigh")}
                          <input
                            inputMode="decimal"
                            value={draft.reference_high}
                            onChange={(event) =>
                              updateLab(row.id, { reference_high: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700 sm:col-span-2">
                          {t("review.valueText")}
                          <input
                            value={draft.value_text}
                            onChange={(event) =>
                              updateLab(row.id, { value_text: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        <CorrectnessFeedback targetType="lab_value" field="value" />
                        <CorrectnessFeedback targetType="lab_flag" field="flag" />
                      </div>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-3 text-xs text-slate-600">{t("review.flagNote")}</p>
            </Card>
          ) : null}

          {medRows.length > 0 ? (
            <Card>
              <h2 className="text-base font-semibold text-slate-900">{t("review.medicines")}</h2>
              <ul className="mt-3 space-y-3">
                {medRows.map((row) => {
                  const draft: MedDraft = { ...medDraftFrom(row), ...(medEdits[row.id] ?? {}) };
                  const highlight = lowConfidence && !row.confirmed_by_user;
                  return (
                    <li
                      key={row.id}
                      className={`rounded-xl border p-3 ${
                        highlight ? "border-amber-400 bg-amber-50" : "border-slate-200 bg-slate-50"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs text-slate-600">
                          {row.confirmed_by_user ? t("review.confirmed") : t("review.unconfirmed")}
                        </span>
                        {highlight ? (
                          <span className="rounded-full border border-amber-400 bg-white px-2 py-0.5 text-xs font-medium text-amber-900">
                            {t("review.checkValue")}
                          </span>
                        ) : null}
                      </div>
                      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.medicineName")}
                          <input
                            value={draft.name}
                            onChange={(event) => updateMed(row.id, { name: event.target.value })}
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.dosage")}
                          <input
                            value={draft.dosage}
                            onChange={(event) =>
                              updateMed(row.id, { dosage: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.frequency")}
                          <input
                            value={draft.frequency}
                            onChange={(event) =>
                              updateMed(row.id, { frequency: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700">
                          {t("review.route")}
                          <input
                            value={draft.route}
                            onChange={(event) => updateMed(row.id, { route: event.target.value })}
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="text-xs font-medium text-slate-700 sm:col-span-2">
                          {t("review.purpose")}
                          <input
                            value={draft.purpose}
                            onChange={(event) =>
                              updateMed(row.id, { purpose: event.target.value })
                            }
                            className={INPUT_CLASS}
                          />
                        </label>
                        <label className="flex items-center gap-2 text-xs font-medium text-slate-700 sm:col-span-2">
                          <input
                            type="checkbox"
                            checked={draft.is_active}
                            onChange={(event) =>
                              updateMed(row.id, { is_active: event.target.checked })
                            }
                            className="h-4 w-4 rounded border-slate-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                          />
                          {t("review.active")}
                        </label>
                      </div>
                      <CorrectnessFeedback targetType="medicine" field="name" />
                    </li>
                  );
                })}
              </ul>
            </Card>
          ) : null}

          {hasRows ? (
            <Card>
              {formError ? (
                <p
                  role="alert"
                  className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900"
                >
                  {formError}
                </p>
              ) : null}
              {successMessage ? (
                <p
                  role="status"
                  className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-900"
                >
                  {successMessage}
                </p>
              ) : null}
              <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                <Button
                  variant="secondary"
                  onClick={() => void submitReview(false)}
                  disabled={reviewMutation.isPending}
                >
                  {reviewMutation.isPending ? t("review.saving") : t("review.saveEdits")}
                </Button>
                <Button
                  onClick={() => void submitReview(true)}
                  disabled={reviewMutation.isPending}
                >
                  {reviewMutation.isPending ? t("review.confirming") : t("review.confirmAll")}
                </Button>
                <Link
                  to={`/members/${document.member_id}/trends`}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
                >
                  {t("member.viewTrends")}
                </Link>
              </div>
              {extractError ? (
                <p role="alert" className="mt-3 text-sm text-red-800">
                  {errorText(extractError, t)}
                </p>
              ) : null}
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}
