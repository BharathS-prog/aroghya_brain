import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./api";
import type {
  AccountDeleteResponse,
  CarePlanResponse,
  ConsentOut,
  ConsentStatusOut,
  ConsentWithdrawResponse,
  CostSaving,
  DocumentOut,
  EmergencyCreateResponse,
  EmergencyRevokeResponse,
  ExtractionOut,
  ExtractionReviewOut,
  FamilyOut,
  Finding,
  LabResultOut,
  MedicationOut,
  MedicineSafetyResponse,
  MemberOut,
  StoredReminder,
  TrendsResponse,
} from "./types";

export const queryKeys = {
  families: ["families"] as const,
  members: (familyId: string) => ["families", familyId, "members"] as const,
  member: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId] as const,
  trends: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId, "trends"] as const,
  documents: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId, "documents"] as const,
  reminders: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId, "reminders"] as const,
  extraction: (documentId: string) => ["documents", documentId, "extraction"] as const,
  documentStatus: (documentId: string) => ["documents", documentId, "status"] as const,
  medicineSafety: (familyId: string) => ["families", familyId, "medicine-safety"] as const,
  consents: ["consents"] as const,
};

export function useFamilies() {
  return useQuery({
    queryKey: queryKeys.families,
    queryFn: () => apiFetch<FamilyOut[]>("/api/v1/families"),
  });
}

export function useMembers(familyId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.members(familyId ?? ""),
    enabled: Boolean(familyId),
    queryFn: () => apiFetch<MemberOut[]>(`/api/v1/families/${familyId}/members`),
  });
}

export function useMember(familyId: string | undefined, memberId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.member(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<MemberOut>(`/api/v1/families/${familyId}/members/${memberId}`),
  });
}

export function useTrends(familyId: string | undefined, memberId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.trends(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<TrendsResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/trends`,
      ),
  });
}

export function useMemberDocuments(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useQuery({
    queryKey: queryKeys.documents(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<DocumentOut[]>(
        `/api/v1/families/${familyId}/members/${memberId}/documents`,
      ),
  });
}

export function useMemberReminders(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useQuery({
    queryKey: queryKeys.reminders(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<StoredReminder[]>(
        `/api/v1/families/${familyId}/members/${memberId}/reminders`,
      ),
  });
}

export function useExtraction(documentId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.extraction(documentId ?? ""),
    enabled: Boolean(documentId),
    queryFn: () => apiFetch<ExtractionOut>(`/api/v1/documents/${documentId}/extraction`),
  });
}

export function useMedicineSafety(familyId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.medicineSafety(familyId ?? ""),
    enabled: Boolean(familyId),
    queryFn: () =>
      apiFetch<MedicineSafetyResponse>(`/api/v1/families/${familyId}/medicine-safety`),
    retry: false,
  });
}

export function useReviewExtraction(documentId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      confirm: boolean;
      lab_results: Record<string, unknown>[];
      medications: Record<string, unknown>[];
    }) =>
      apiFetch<ExtractionReviewOut>(`/api/v1/documents/${documentId}/extraction`, {
        method: "PATCH",
        body: payload,
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.extraction(data.document.id), {
        document: data.document,
        lab_results: data.lab_results,
        medications: data.medications,
        all_confirmed: data.all_confirmed,
      });
      queryClient.invalidateQueries({ queryKey: ["families"] });
    },
  });
}

export function useCarePlan(familyId: string | undefined, memberId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (language: "en" | "ta") =>
      apiFetch<CarePlanResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/care-plan`,
        {
          method: "POST",
          body: { language, create_reminders: true },
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.reminders(familyId ?? "", memberId ?? ""),
      });
    },
  });
}

export function useCreateEmergency(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useMutation({
    mutationFn: () =>
      apiFetch<EmergencyCreateResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/emergency-summary`,
        { method: "POST" },
      ),
  });
}

export function useRevokeEmergency(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useMutation({
    mutationFn: () =>
      apiFetch<EmergencyRevokeResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/emergency-summary`,
        { method: "DELETE" },
      ),
  });
}

export function useConsents(enabled = true) {
  return useQuery({
    queryKey: queryKeys.consents,
    enabled,
    queryFn: () => apiFetch<ConsentStatusOut>("/api/v1/me/consents"),
    retry: false,
  });
}

export function useGrantConsent() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (noticeVersion: string) =>
      apiFetch<ConsentOut>("/api/v1/me/consents", {
        method: "POST",
        body: { notice_version: noticeVersion },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.consents });
    },
  });
}

export function useWithdrawConsent() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<ConsentWithdrawResponse>("/api/v1/me/consents", { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.consents });
    },
  });
}

export function useUpdateFamily(familyId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: { delete_raw_uploads_after_ocr?: boolean }) =>
      apiFetch<FamilyOut>(`/api/v1/families/${familyId}`, {
        method: "PATCH",
        body: patch,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.families });
    },
  });
}

export function useExportData() {
  return useMutation({
    mutationFn: () => apiFetch<Record<string, unknown>>("/api/v1/me/export"),
  });
}

export function useDeleteAccount() {
  return useMutation({
    mutationFn: () => apiFetch<AccountDeleteResponse>("/api/v1/me", { method: "DELETE" }),
  });
}

export type {
  CostSaving,
  DocumentOut,
  EmergencyCreateResponse,
  Finding,
  LabResultOut,
  MedicationOut,
  MemberOut,
};
