import { useQuery } from "@tanstack/react-query";
import { useState, type ChangeEvent, type DragEvent, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components/ui";
import {
  ApiError,
  apiFetch,
  duplicateDocumentId,
  errorCode,
  errorMessage,
  uploadDocumentWithProgress,
} from "../lib/api";
import { memberLabel } from "../lib/format";
import { queryKeys, useMembers } from "../lib/hooks";
import type { DocumentOut } from "../lib/types";
import { useFamilySelection } from "../lib/useFamily";

const MAX_BYTES = 10_000_000;
const ALLOWED_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "webp"];
const ALLOWED_MIME = ["application/pdf", "image/jpeg", "image/png", "image/webp"];
const DOC_TYPES = [
  "lab_report",
  "prescription",
  "discharge_summary",
  "imaging",
  "wearable_export",
  "other",
] as const;

function validateFile(file: File, t: (key: string) => string): string | null {
  if (file.size > MAX_BYTES) {
    return t("upload.tooLarge");
  }
  const extension = file.name.toLowerCase().split(".").pop() ?? "";
  const mime = (file.type || "").split(";")[0].trim().toLowerCase();
  const typeOk =
    !mime || mime === "application/octet-stream" || ALLOWED_MIME.includes(mime);
  if (!ALLOWED_EXTENSIONS.includes(extension) || !typeOk) {
    return t("upload.badType");
  }
  return null;
}

type UploadPhase = "idle" | "uploading" | "uploaded" | "duplicate" | "error";

export default function UploadPage() {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
  const [searchParams] = useSearchParams();
  const { familyId, isLoading: familyLoading, error: familyError } = useFamilySelection();
  const membersQuery = useMembers(familyId ?? undefined);
  const members = membersQuery.data ?? [];

  const [selectedMemberId, setSelectedMemberId] = useState<string | null>(null);
  const [docType, setDocType] = useState<string>("lab_report");
  const [file, setFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [phase, setPhase] = useState<UploadPhase>("idle");
  const [progress, setProgress] = useState(0);
  const [documentId, setDocumentId] = useState<string | null>(null);
  const [duplicateId, setDuplicateId] = useState<string | null>(null);
  const [duplicateMessage, setDuplicateMessage] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<unknown>(null);

  const queryMemberId = searchParams.get("member");
  const defaultMemberId =
    queryMemberId && members.some((item) => item.id === queryMemberId)
      ? queryMemberId
      : (members[0]?.id ?? "");
  const memberId = selectedMemberId ?? defaultMemberId;

  const statusQuery = useQuery({
    queryKey: queryKeys.documentStatus(documentId ?? ""),
    enabled: Boolean(documentId) && phase === "uploaded",
    queryFn: () => apiFetch<DocumentOut>(`/api/v1/documents/${documentId}`),
    refetchInterval: (query) => {
      if (query.state.status === "error") {
        return false;
      }
      const status = query.state.data?.status;
      if (!status || status === "processing") {
        return 1500;
      }
      return false;
    },
    retry: false,
  });

  const pickFile = (selected: File | null) => {
    setUploadError(null);
    setClientError(null);
    setPhase("idle");
    setDocumentId(null);
    setDuplicateId(null);
    setDuplicateMessage(null);
    if (!selected) {
      setFile(null);
      return;
    }
    const problem = validateFile(selected, t);
    if (problem) {
      setClientError(problem);
      setFile(null);
      return;
    }
    setFile(selected);
  };

  const handleFileInput = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0] ?? null);
    // Reset so the same file can be picked again after an error.
    event.target.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    const dropped = event.dataTransfer.files?.[0] ?? null;
    pickFile(dropped);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!familyId || !memberId || !file) {
      return;
    }
    setUploadError(null);
    setDuplicateId(null);
    setDuplicateMessage(null);
    setProgress(0);
    setPhase("uploading");
    const formData = new FormData();
    formData.append("family_id", familyId);
    formData.append("member_id", memberId);
    formData.append("file", file);
    formData.append("doc_type", docType);
    formData.append("title", file.name);
    formData.append("language", language);
    try {
      const result = await uploadDocumentWithProgress<DocumentOut>(
        "/api/v1/documents/upload",
        formData,
        setProgress,
      );
      setDocumentId(result.data.id);
      setPhase("uploaded");
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "DUPLICATE_DOCUMENT") {
        setDuplicateId(duplicateDocumentId(caught));
        setDuplicateMessage(errorMessage(caught));
        setPhase("duplicate");
        return;
      }
      setUploadError(caught);
      setPhase("error");
    }
  };

  if (familyLoading || membersQuery.isLoading) {
    return <LoadingState />;
  }
  if (familyError) {
    return <ErrorState error={familyError} />;
  }
  if (membersQuery.error) {
    return <ErrorState error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />;
  }

  const polledDocument = statusQuery.data;
  const documentStatus = polledDocument?.status ?? "processing";
  const canReview =
    phase === "uploaded" &&
    ["uploaded", "needs_confirmation", "extracted", "reviewed", "failed"].includes(documentStatus);

  return (
    <div>
      <PageHeader title={t("upload.title")} subtitle={t("upload.extractNeeded")} />

      {members.length === 0 ? (
        <EmptyState title={t("upload.noMember")} />
      ) : (
        <form onSubmit={(event) => void handleSubmit(event)} className="space-y-4">
          <Card>
            <label htmlFor="upload-member" className="block text-sm font-medium text-slate-800">
              {t("upload.member")}
            </label>
            <select
              id="upload-member"
              value={memberId}
              onChange={(event) => setSelectedMemberId(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 sm:max-w-sm"
            >
              <option value="">{t("upload.chooseMember")}</option>
              {members.map((member) => (
                <option key={member.id} value={member.id}>
                  {memberLabel(member)}
                </option>
              ))}
            </select>
            <label
              htmlFor="upload-doc-type"
              className="mt-4 block text-sm font-medium text-slate-800"
            >
              {t("upload.docType")}
            </label>
            <select
              id="upload-doc-type"
              value={docType}
              onChange={(event) => setDocType(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 sm:max-w-sm"
            >
              {DOC_TYPES.map((type) => (
                <option key={type} value={type}>
                  {t(`upload.docTypes.${type}`)}
                </option>
              ))}
            </select>
          </Card>

          <Card>
            <div
              onDragOver={(event) => event.preventDefault()}
              onDrop={handleDrop}
              className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-5 text-center"
            >
              <p className="text-base font-semibold text-slate-900">{t("upload.dropTitle")}</p>
              <p className="mt-1 text-sm text-slate-600">{t("upload.dropHint")}</p>
              <div className="mt-4 flex flex-col justify-center gap-2 sm:flex-row">
                <label className="inline-flex cursor-pointer items-center justify-center rounded-lg bg-arogya-700 px-3 py-2 text-sm font-medium text-white hover:bg-arogya-800 focus-within:outline-none focus-within:ring-2 focus-within:ring-arogya-600 focus-within:ring-offset-1">
                  {t("upload.chooseFile")}
                  <input
                    type="file"
                    className="sr-only"
                    accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
                    aria-label={t("upload.chooseFile")}
                    onChange={handleFileInput}
                  />
                </label>
                <label className="inline-flex cursor-pointer items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus-within:outline-none focus-within:ring-2 focus-within:ring-slate-500 focus-within:ring-offset-1">
                  {t("upload.takePhoto")}
                  <input
                    type="file"
                    className="sr-only"
                    accept="image/jpeg,image/png,image/webp"
                    capture="environment"
                    aria-label={t("upload.camera")}
                    onChange={handleFileInput}
                  />
                </label>
              </div>
              {file ? (
                <p className="mt-3 text-sm text-slate-800">
                  {t("upload.selected")}: <span className="font-medium">{file.name}</span> ·{" "}
                  {Math.max(1, Math.round(file.size / 1024))} KB
                </p>
              ) : null}
            </div>

            {clientError ? (
              <p role="alert" className="mt-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
                {clientError}
              </p>
            ) : null}

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="submit"
                disabled={!file || !memberId || !familyId || phase === "uploading"}
                className="rounded-lg bg-arogya-700 px-4 py-2 text-sm font-semibold text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {phase === "uploading" ? t("upload.uploading") : t("upload.title")}
              </button>
              {phase === "uploading" ? (
                <div className="w-full sm:w-56">
                  <div
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={progress}
                    aria-label={t("upload.uploading")}
                    className="h-2 w-full overflow-hidden rounded-full bg-slate-200"
                  >
                    <div
                      className="h-full rounded-full bg-arogya-600 transition-all"
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{progress}%</p>
                </div>
              ) : null}
            </div>

            <div aria-live="polite" className="mt-4 space-y-2">
              {phase === "uploading" ? (
                <p className="text-sm text-slate-700">
                  {t("upload.uploading")} {progress}%
                </p>
              ) : null}

              {phase === "uploaded" ? (
                statusQuery.isError ? (
                  <ErrorState
                    error={statusQuery.error}
                    onRetry={() => void statusQuery.refetch()}
                  />
                ) : (
                  <div className="rounded-xl border border-slate-200 bg-white p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm text-slate-700">{t("upload.selected")}:</span>
                      <StatusBadge status={documentStatus} />
                    </div>
                    {documentStatus === "processing" ? (
                      <p className="mt-1 text-sm text-slate-600">{t("upload.processing")}</p>
                    ) : null}
                    {documentStatus === "failed" ? (
                      <p className="mt-1 text-sm text-red-800">{t("upload.failed")}</p>
                    ) : null}
                    {canReview && documentId ? (
                      <Link
                        to={`/documents/${documentId}/review`}
                        className="mt-2 inline-block rounded-lg bg-arogya-700 px-3 py-2 text-sm font-medium text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                      >
                        {t("upload.review")}
                      </Link>
                    ) : null}
                  </div>
                )
              ) : null}

              {phase === "duplicate" ? (
                <div role="alert" className="rounded-xl border border-orange-300 bg-orange-50 p-3">
                  <p className="font-semibold text-orange-900">{t("upload.duplicateTitle")}</p>
                  <p className="mt-1 text-sm text-orange-900">{t("upload.duplicateHint")}</p>
                  {duplicateMessage ? (
                    <p className="mt-1 text-xs text-orange-800">{duplicateMessage}</p>
                  ) : null}
                  {duplicateId ? (
                    <Link
                      to={`/documents/${duplicateId}/review`}
                      className="mt-2 inline-block rounded-lg bg-arogya-700 px-3 py-2 text-sm font-medium text-white hover:bg-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
                    >
                      {t("upload.openExisting")}
                    </Link>
                  ) : null}
                </div>
              ) : null}

              {phase === "error" ? (
                <div>
                  <ErrorState error={uploadError} />
                  {errorCode(uploadError) === "DUPLICATE_DOCUMENT" ? (
                    <p className="mt-1 text-sm text-slate-600">{t("upload.duplicateHint")}</p>
                  ) : null}
                </div>
              ) : null}
            </div>
          </Card>
        </form>
      )}
    </div>
  );
}
