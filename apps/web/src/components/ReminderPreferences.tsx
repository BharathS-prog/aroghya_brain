import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card } from "./ui";
import { errorMessage } from "../lib/api";
import { useProfile, useUpdateProfile } from "../lib/hooks";
import type { PilotProfileOut } from "../lib/types";

function ReminderForm({ profile }: { profile: PilotProfileOut }) {
  const { t } = useTranslation();
  const updateProfile = useUpdateProfile();
  const [quietStart, setQuietStart] = useState(profile.quiet_hours_start);
  const [quietEnd, setQuietEnd] = useState(profile.quiet_hours_end);
  const [emailOptIn, setEmailOptIn] = useState(profile.email_opt_in);
  const [whatsappOptIn, setWhatsappOptIn] = useState(profile.whatsapp_opt_in);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setStatus(null);
    setError(null);
    try {
      await updateProfile.mutateAsync({
        quiet_hours_start: quietStart,
        quiet_hours_end: quietEnd,
        email_opt_in: emailOptIn,
        whatsapp_opt_in: whatsappOptIn,
      });
      setStatus(t("settings.reminderSaved"));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  return (
    <Card>
      <h2 className="text-base font-semibold text-slate-900">
        {t("settings.reminderTitle")}
      </h2>
      <p className="mt-1 text-xs text-slate-600">{t("settings.reminderHint")}</p>
      <form onSubmit={(event) => void save(event)} className="mt-3 space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-medium text-slate-700">
            {t("settings.quietStart")}
            <input
              type="time"
              value={quietStart}
              onChange={(event) => setQuietStart(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            {t("settings.quietEnd")}
            <input
              type="time"
              value={quietEnd}
              onChange={(event) => setQuietEnd(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
            />
          </label>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-800">
          <input
            type="checkbox"
            checked={emailOptIn}
            onChange={(event) => setEmailOptIn(event.target.checked)}
            className="h-4 w-4 rounded border-slate-300"
          />
          {t("settings.emailOptIn")}
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-800">
          <input
            type="checkbox"
            checked={whatsappOptIn}
            onChange={(event) => setWhatsappOptIn(event.target.checked)}
            className="h-4 w-4 rounded border-slate-300"
          />
          {t("settings.whatsappOptIn")}
        </label>
        {status ? (
          <p role="status" className="text-sm text-emerald-800">
            {status}
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-red-800">
            {error}
          </p>
        ) : null}
        <Button type="submit" disabled={updateProfile.isPending}>
          {updateProfile.isPending ? t("plans.saving") : t("settings.reminderSave")}
        </Button>
      </form>
    </Card>
  );
}

export default function ReminderPreferences() {
  const profileQuery = useProfile();
  if (profileQuery.isError || !profileQuery.data) {
    return null;
  }
  const profile = profileQuery.data;
  const key = `${profile.quiet_hours_start}|${profile.quiet_hours_end}|${profile.email_opt_in}|${profile.whatsapp_opt_in}`;
  return <ReminderForm key={key} profile={profile} />;
}
