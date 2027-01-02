import { type FormEvent, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { errorMessage } from "../lib/api";
import { calcAge, humanize } from "../lib/format";
import { useUpdateMember } from "../lib/hooks";
import type { MemberOut } from "../lib/types";
import { Button } from "./ui";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const RELATIONS = [
  "self",
  "father",
  "mother",
  "grandfather",
  "grandmother",
  "son",
  "daughter",
  "spouse",
  "brother",
  "sister",
  "other",
];
const GENDERS = ["male", "female", "other", "undisclosed"];

function cleanTag(value: string): string {
  return value.trim().replace(/\s+/g, " ");
}

function TagEditor({
  id,
  label,
  hint,
  tags,
  suggestions,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  tags: string[];
  suggestions: string[];
  onChange: (next: string[]) => void;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState("");

  const add = (raw: string) => {
    const tag = cleanTag(raw);
    if (!tag) {
      return;
    }
    if (tags.some((item) => item.toLowerCase() === tag.toLowerCase())) {
      setDraft("");
      return;
    }
    onChange([...tags, tag]);
    setDraft("");
  };

  const remove = (tag: string) => {
    onChange(tags.filter((item) => item !== tag));
  };

  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium text-slate-800">
        {label}
      </label>
      <p className="mt-0.5 text-xs text-slate-500">{hint}</p>
      {tags.length > 0 ? (
        <ul className="mt-2 flex flex-wrap gap-1.5">
          {tags.map((tag) => (
            <li
              key={tag}
              className="inline-flex items-center gap-1 rounded-full border border-arogya-200 bg-arogya-50 px-2 py-0.5 text-xs text-arogya-900"
            >
              <span>{tag}</span>
              <button
                type="button"
                onClick={() => remove(tag)}
                aria-label={t("member.removeTag", { tag })}
                className="rounded-full px-1 text-arogya-800 hover:bg-arogya-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="mt-2 flex gap-2">
        <input
          id={id}
          type="text"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              add(draft);
            }
          }}
          placeholder={t("member.tagPlaceholder")}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
        />
        <Button variant="secondary" onClick={() => add(draft)}>
          {t("member.addTag")}
        </Button>
      </div>
      {suggestions.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {suggestions.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              onClick={() => add(suggestion)}
              className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
            >
              + {suggestion}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export default function MemberEditModal({
  familyId,
  member,
  onClose,
}: {
  familyId: string;
  member: MemberOut;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const updateMutation = useUpdateMember(familyId, member.id);
  const initialAge = calcAge(member.date_of_birth);
  const [displayName, setDisplayName] = useState(member.display_name);
  const [relation, setRelation] = useState(member.relation);
  const [dateOfBirth, setDateOfBirth] = useState(member.date_of_birth ?? "");
  const [age, setAge] = useState(initialAge !== null ? String(initialAge) : "");
  const [gender, setGender] = useState(member.gender ?? "");
  const [bloodGroup, setBloodGroup] = useState(member.blood_group ?? "");
  const [preferredLanguage, setPreferredLanguage] = useState(
    member.preferred_language === "ta" ? "ta" : "en",
  );
  const [conditions, setConditions] = useState<string[]>(member.conditions);
  const [allergies, setAllergies] = useState<string[]>(member.allergies);
  const [emergencyName, setEmergencyName] = useState(member.emergency_contact_name ?? "");
  const [emergencyPhone, setEmergencyPhone] = useState(member.emergency_contact_phone ?? "");
  const [error, setError] = useState<string | null>(null);

  const conditionSuggestions = t("member.conditionSuggestions", {
    returnObjects: true,
  }) as unknown as string[];
  const allergySuggestions = t("member.allergySuggestions", {
    returnObjects: true,
  }) as unknown as string[];

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const handleDobChange = (value: string) => {
    setDateOfBirth(value);
    if (value) {
      const computed = calcAge(value);
      if (computed !== null) {
        setAge(String(computed));
      }
    }
  };

  const handleAgeChange = (value: string) => {
    setAge(value);
    if (/^\d+$/.test(value)) {
      const years = Number(value);
      if (years >= 0 && years <= 130) {
        setDateOfBirth(`${new Date().getFullYear() - years}-01-01`);
      }
    }
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    const name = displayName.trim();
    if (!name) {
      setError(t("member.nameRequired"));
      return;
    }
    if (age.trim() !== "") {
      const years = Number(age);
      if (!Number.isInteger(years) || years < 0 || years > 130) {
        setError(t("member.ageInvalid"));
        return;
      }
    }
    if (dateOfBirth) {
      const parsed = new Date(`${dateOfBirth}T00:00:00`);
      if (Number.isNaN(parsed.getTime())) {
        setError(t("member.ageInvalid"));
        return;
      }
      const today = new Date();
      today.setHours(23, 59, 59, 999);
      if (parsed > today) {
        setError(t("member.dobFuture"));
        return;
      }
    }
    const phone = emergencyPhone.trim();
    if (phone) {
      const digits = phone.replace(/\D/g, "");
      if (!/^[0-9+\-\s()]+$/.test(phone) || digits.length < 7 || digits.length > 15) {
        setError(t("member.phoneInvalid"));
        return;
      }
    }
    try {
      await updateMutation.mutateAsync({
        display_name: name,
        relation,
        date_of_birth: dateOfBirth || null,
        gender: gender || null,
        blood_group: bloodGroup || null,
        preferred_language: preferredLanguage,
        conditions,
        allergies,
        emergency_contact_name: emergencyName.trim() || null,
        emergency_contact_phone: phone || null,
      });
      onClose();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-3 sm:p-6">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="my-4 w-full max-w-2xl rounded-2xl border border-slate-200 bg-white p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id={titleId} className="text-lg font-semibold text-slate-900">
            {t("member.editTitle")}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("app.close")}
            className="rounded-lg px-2 py-1 text-lg leading-none text-slate-500 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
          >
            ×
          </button>
        </div>

        <form onSubmit={(event) => void submit(event)} className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="member-edit-name" className="text-sm font-medium text-slate-800">
                {t("member.displayName")}
              </label>
              <input
                id="member-edit-name"
                type="text"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                required
                maxLength={120}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
            <div>
              <label htmlFor="member-edit-relation" className="text-sm font-medium text-slate-800">
                {t("member.relationLabel")}
              </label>
              <select
                id="member-edit-relation"
                value={relation}
                onChange={(event) => setRelation(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                {RELATIONS.map((value) => (
                  <option key={value} value={value}>
                    {t(`member.${value}`, { defaultValue: humanize(value) })}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="member-edit-dob" className="text-sm font-medium text-slate-800">
                {t("member.dateOfBirth")}
              </label>
              <input
                id="member-edit-dob"
                type="date"
                value={dateOfBirth}
                onChange={(event) => handleDobChange(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
            <div>
              <label htmlFor="member-edit-age" className="text-sm font-medium text-slate-800">
                {t("member.ageLabel")}
              </label>
              <input
                id="member-edit-age"
                type="number"
                inputMode="numeric"
                min={0}
                max={130}
                value={age}
                onChange={(event) => handleAgeChange(event.target.value)}
                aria-describedby="member-edit-age-hint"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
          </div>
          <p id="member-edit-age-hint" className="text-xs text-slate-500">
            {t("member.ageHint")}
          </p>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="member-edit-gender" className="text-sm font-medium text-slate-800">
                {t("member.genderLabel")}
              </label>
              <select
                id="member-edit-gender"
                value={gender}
                onChange={(event) => setGender(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                <option value="">{t("app.notRecorded")}</option>
                {GENDERS.map((value) => (
                  <option key={value} value={value}>
                    {t(`member.genders.${value}`)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="member-edit-blood-group"
                className="text-sm font-medium text-slate-800"
              >
                {t("member.bloodGroupLabel")}
              </label>
              <select
                id="member-edit-blood-group"
                value={bloodGroup}
                onChange={(event) => setBloodGroup(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                <option value="">{t("app.notRecorded")}</option>
                {BLOOD_GROUPS.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="member-edit-language"
                className="text-sm font-medium text-slate-800"
              >
                {t("member.preferredLanguageLabel")}
              </label>
              <select
                id="member-edit-language"
                value={preferredLanguage}
                onChange={(event) => setPreferredLanguage(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              >
                <option value="en">English</option>
                <option value="ta">தமிழ்</option>
              </select>
            </div>
          </div>

          <TagEditor
            id="member-edit-conditions"
            label={t("member.conditionsLabel")}
            hint={t("member.tagHint")}
            tags={conditions}
            suggestions={conditionSuggestions}
            onChange={setConditions}
          />
          <TagEditor
            id="member-edit-allergies"
            label={t("member.allergiesLabel")}
            hint={t("member.tagHint")}
            tags={allergies}
            suggestions={allergySuggestions}
            onChange={setAllergies}
          />

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="member-edit-emergency-name" className="text-sm font-medium text-slate-800">
                {t("member.emergencyName")}
              </label>
              <input
                id="member-edit-emergency-name"
                type="text"
                value={emergencyName}
                onChange={(event) => setEmergencyName(event.target.value)}
                maxLength={120}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
            <div>
              <label htmlFor="member-edit-emergency-phone" className="text-sm font-medium text-slate-800">
                {t("member.emergencyPhone")}
              </label>
              <input
                id="member-edit-emergency-phone"
                type="tel"
                value={emergencyPhone}
                onChange={(event) => setEmergencyPhone(event.target.value)}
                maxLength={40}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
              />
            </div>
          </div>

          <p className="rounded-lg border border-sky-200 bg-sky-50 p-2 text-xs text-sky-900">
            {t("member.syncNote")}
          </p>

          {error ? (
            <p
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900"
            >
              {error}
            </p>
          ) : null}

          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>
              {t("app.cancel")}
            </Button>
            <Button type="submit" disabled={updateMutation.isPending}>
              {updateMutation.isPending ? t("member.savingChanges") : t("member.saveChanges")}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
