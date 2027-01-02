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
  FeedbackResponse,
  Finding,
  LabResultOut,
  MedicationOut,
  MedicineSafetyResponse,
  MemberOut,
  MemberSafetyResponse,
  PilotProfileOut,
  PlanOut,
  StoredReminder,
  SubscriptionOut,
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
  medications: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId, "medications"] as const,
  memberSafety: (familyId: string, memberId: string) =>
    ["families", familyId, "members", memberId, "medicine-safety"] as const,
  consents: ["consents"] as const,
  profile: ["profile"] as const,
  plans: ["plans"] as const,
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

export function useUpdateMember(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiFetch<MemberOut>(`/api/v1/families/${familyId}/members/${memberId}`, {
        method: "PATCH",
        body: payload,
      }),
    onSuccess: (data) => {
      if (familyId && memberId) {
        queryClient.setQueryData(queryKeys.member(familyId, memberId), data);
        queryClient.setQueryData<MemberOut[]>(
          queryKeys.members(familyId),
          (current) =>
            current ? current.map((item) => (item.id === data.id ? data : item)) : current,
        );
      }
      void queryClient.invalidateQueries({ queryKey: queryKeys.families });
    },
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

export interface MedicationInput {
  name: string;
  dosage?: string | null;
  frequency?: string | null;
  is_active?: boolean;
}

export function useMemberMedications(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useQuery({
    queryKey: queryKeys.medications(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<MedicationOut[]>(
        `/api/v1/families/${familyId}/members/${memberId}/medications`,
      ),
  });
}

export function useMemberSafety(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  return useQuery({
    queryKey: queryKeys.memberSafety(familyId ?? "", memberId ?? ""),
    enabled: Boolean(familyId && memberId),
    queryFn: () =>
      apiFetch<MemberSafetyResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/medicine-safety`,
      ),
    retry: false,
  });
}

function invalidateMemberMedicineQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  familyId: string | undefined,
  memberId: string | undefined,
) {
  if (!familyId || !memberId) {
    return;
  }
  void queryClient.invalidateQueries({ queryKey: queryKeys.medications(familyId, memberId) });
  void queryClient.invalidateQueries({ queryKey: queryKeys.memberSafety(familyId, memberId) });
  void queryClient.invalidateQueries({ queryKey: queryKeys.medicineSafety(familyId) });
}

export function useCreateMedication(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: MedicationInput) =>
      apiFetch<MedicationOut>(
        `/api/v1/families/${familyId}/members/${memberId}/medications`,
        { method: "POST", body: payload },
      ),
    onSuccess: () => {
      invalidateMemberMedicineQueries(queryClient, familyId, memberId);
    },
  });
}

export function useUpdateMedication(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { medicationId: string; patch: Partial<MedicationInput> }) =>
      apiFetch<MedicationOut>(
        `/api/v1/families/${familyId}/members/${memberId}/medications/${input.medicationId}`,
        { method: "PATCH", body: input.patch },
      ),
    onSuccess: () => {
      invalidateMemberMedicineQueries(queryClient, familyId, memberId);
    },
  });
}

export function useDeleteMedication(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (medicationId: string) =>
      apiFetch<void>(
        `/api/v1/families/${familyId}/members/${memberId}/medications/${medicationId}`,
        { method: "DELETE" },
      ),
    onSuccess: () => {
      invalidateMemberMedicineQueries(queryClient, familyId, memberId);
    },
  });
}

export function useRunSafetyCheck(
  familyId: string | undefined,
  memberId: string | undefined,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<MemberSafetyResponse>(
        `/api/v1/families/${familyId}/members/${memberId}/medicine-safety`,
        { method: "POST" },
      ),
    onSuccess: (data) => {
      if (familyId && memberId) {
        queryClient.setQueryData(queryKeys.memberSafety(familyId, memberId), data);
      }
    },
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

export function useProfile(enabled = true) {
  return useQuery({
    queryKey: queryKeys.profile,
    enabled,
    queryFn: () => apiFetch<PilotProfileOut>("/api/v1/me/profile"),
    retry: false,
  });
}

export function useUpdateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: Record<string, unknown>) =>
      apiFetch<PilotProfileOut>("/api/v1/me/profile", { method: "PATCH", body: patch }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.profile, data);
    },
  });
}

export function usePlans() {
  return useQuery({
    queryKey: queryKeys.plans,
    queryFn: () => apiFetch<PlanOut[]>("/api/v1/plans"),
    retry: false,
  });
}

export function useCreateSubscription() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (planCode: string) =>
      apiFetch<SubscriptionOut>("/api/v1/me/subscription", {
        method: "POST",
        body: { plan_code: planCode },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.profile });
    },
  });
}

export function useUpdateBilling() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: Record<string, unknown>) =>
      apiFetch<PilotProfileOut>("/api/v1/me/billing", { method: "PATCH", body: patch }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.profile, data);
    },
  });
}

export function useSubmitFeedback() {
  return useMutation({
    mutationFn: (payload: {
      target_type: "lab_value" | "lab_flag" | "medicine" | "finding";
      field?: "value" | "flag" | "name" | "dosage" | "frequency";
      is_correct: boolean;
      corrected_value?: string | null;
    }) =>
      apiFetch<FeedbackResponse>("/api/v1/feedback/correctness", {
        method: "POST",
        body: payload,
      }),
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
