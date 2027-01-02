import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { apiFetch, errorMessage } from "../lib/api";
import { queryKeys } from "../lib/hooks";
import type { FamilyOut } from "../lib/types";
import { Button, Card } from "./ui";

/**
 * Onboarding card for an account with no family or no members.
 * The button creates the missing family and a default self member.
 */
export default function StartProfileCard({ familyId }: { familyId: string | null }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasFamily = Boolean(familyId);

  const createProfile = async () => {
    setBusy(true);
    setError(null);
    try {
      let targetFamilyId = familyId;
      if (!targetFamilyId) {
        const family = await apiFetch<FamilyOut>("/api/v1/families", {
          method: "POST",
          body: {
            name: t("onboarding.defaultFamilyName"),
            primary_language: "en",
          },
        });
        targetFamilyId = family.id;
      }
      await apiFetch(`/api/v1/families/${targetFamilyId}/members`, {
        method: "POST",
        body: {
          display_name: t("onboarding.defaultMemberName"),
          relation: "self",
        },
      });
      await queryClient.invalidateQueries({ queryKey: queryKeys.families });
      if (targetFamilyId) {
        await queryClient.invalidateQueries({
          queryKey: queryKeys.members(targetFamilyId),
        });
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <h2 className="text-base font-semibold text-slate-900">
        {t("home.onboardingTitle")}
      </h2>
      <p className="mt-1 text-sm text-slate-700">
        {t(hasFamily ? "home.onboardingMembersHint" : "home.onboardingHint")}
      </p>
      <div className="mt-4">
        <Button onClick={() => void createProfile()} disabled={busy}>
          {busy
            ? t("home.creatingProfile")
            : t(hasFamily ? "home.addFamilyMember" : "home.createProfile")}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="mt-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
          {error}
        </p>
      ) : null}
    </Card>
  );
}
