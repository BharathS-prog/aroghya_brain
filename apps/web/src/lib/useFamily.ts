import { useState } from "react";

import { useFamilies } from "./hooks";
import type { FamilyOut } from "./types";

const FAMILY_STORAGE_KEY = "arogya.family";

function readStoredFamily(): string | null {
  try {
    return window.sessionStorage.getItem(FAMILY_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function useFamilySelection() {
  const familiesQuery = useFamilies();
  const families = familiesQuery.data ?? [];
  const [selectedId, setSelectedId] = useState<string | null>(() => readStoredFamily());
  const storedIsValid = selectedId !== null && families.some((item) => item.id === selectedId);
  const familyId = storedIsValid ? selectedId : (families[0]?.id ?? null);

  const selectFamily = (nextId: string) => {
    setSelectedId(nextId);
    try {
      window.sessionStorage.setItem(FAMILY_STORAGE_KEY, nextId);
    } catch {
      // Ignore storage errors.
    }
  };

  const family: FamilyOut | undefined = families.find((item) => item.id === familyId);
  return {
    families,
    familyId: family?.id ?? null,
    family,
    selectFamily,
    isLoading: familiesQuery.isLoading,
    error: familiesQuery.error,
    refetch: familiesQuery.refetch,
  };
}
