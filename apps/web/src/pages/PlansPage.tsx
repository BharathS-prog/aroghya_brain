import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { errorMessage } from "../lib/api";
import {
  useCreateSubscription,
  usePlans,
  useProfile,
  useUpdateBilling,
} from "../lib/hooks";
import type { PilotProfileOut } from "../lib/types";

function BillingForm({ profile }: { profile: PilotProfileOut }) {
  const { t } = useTranslation();
  const billing = useUpdateBilling();
  const [gstin, setGstin] = useState(profile.gstin ?? "");
  const [legalName, setLegalName] = useState(profile.legal_name ?? "");
  const [billingAddress, setBillingAddress] = useState(profile.billing_address ?? "");
  const [billingState, setBillingState] = useState(profile.billing_state ?? "");
  const [postalCode, setPostalCode] = useState(profile.billing_postal_code ?? "");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const saveBilling = async (event: FormEvent) => {
    event.preventDefault();
    setMessage(null);
    setError(null);
    try {
      await billing.mutateAsync({
        gstin: gstin.trim() || null,
        legal_name: legalName.trim() || null,
        billing_address: billingAddress.trim() || null,
        billing_state: billingState.trim() || null,
        billing_postal_code: postalCode.trim() || null,
      });
      setMessage(t("plans.billingSaved"));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  return (
    <Card className="mt-5">
      <h2 className="text-base font-semibold text-slate-900">{t("plans.billingTitle")}</h2>
      <p className="mt-1 text-xs text-slate-600">{t("plans.billingHint")}</p>
      {error ? (
        <p role="alert" className="mt-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
          {error}
        </p>
      ) : null}
      {message ? (
        <p role="status" className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-900">
          {message}
        </p>
      ) : null}
      <form onSubmit={(event) => void saveBilling(event)} className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="text-xs font-medium text-slate-700">
          {t("plans.gstin")}
          <input
            value={gstin}
            onChange={(event) => setGstin(event.target.value)}
            placeholder="33ABCDE1234F1Z5"
            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
          />
        </label>
        <label className="text-xs font-medium text-slate-700">
          {t("plans.legalName")}
          <input
            value={legalName}
            onChange={(event) => setLegalName(event.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
          />
        </label>
        <label className="text-xs font-medium text-slate-700 sm:col-span-2">
          {t("plans.billingAddress")}
          <input
            value={billingAddress}
            onChange={(event) => setBillingAddress(event.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
          />
        </label>
        <label className="text-xs font-medium text-slate-700">
          {t("plans.billingState")}
          <input
            value={billingState}
            onChange={(event) => setBillingState(event.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
          />
        </label>
        <label className="text-xs font-medium text-slate-700">
          {t("plans.postalCode")}
          <input
            value={postalCode}
            onChange={(event) => setPostalCode(event.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
          />
        </label>
        <div className="sm:col-span-2">
          <Button type="submit" disabled={billing.isPending}>
            {billing.isPending ? t("plans.saving") : t("plans.saveBilling")}
          </Button>
        </div>
      </form>
      <p className="mt-2 text-xs text-slate-500">{t("plans.noCardData")}</p>
    </Card>
  );
}

export default function PlansPage() {
  const { t } = useTranslation();
  const plansQuery = usePlans();
  const profileQuery = useProfile();
  const subscription = useCreateSubscription();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (plansQuery.isLoading || profileQuery.isLoading) {
    return <LoadingState />;
  }
  if (plansQuery.error) {
    return <ErrorState error={plansQuery.error} onRetry={() => void plansQuery.refetch()} />;
  }
  if (profileQuery.error) {
    return <ErrorState error={profileQuery.error} onRetry={() => void profileQuery.refetch()} />;
  }

  const profile = profileQuery.data;
  const plans = plansQuery.data ?? [];
  const usage = profile?.usage;

  const subscribe = async (planCode: string) => {
    setMessage(null);
    setError(null);
    try {
      const result = await subscription.mutateAsync(planCode);
      setMessage(
        result.short_url
          ? `${t("plans.subscriptionStarted")} ${result.short_url}`
          : t("plans.subscriptionStarted"),
      );
    } catch (caught) {
      setError(errorMessage(caught));
    }
  };

  return (
    <div>
      <PageHeader title={t("plans.title")} subtitle={t("plans.subtitle")} />
      {profile ? (
        <Card className="mb-4">
          <p className="text-sm text-slate-700">
            {t("plans.currentPlan")}:{" "}
            <span className="font-semibold text-slate-900">
              {profile.plan?.name ?? profile.plan_code}
            </span>{" "}
            · {profile.plan_status}
          </p>
          {usage ? (
            <p className="mt-1 text-xs text-slate-600">
              {t("plans.usage", {
                members: usage.members,
                maxMembers: usage.max_members ?? "∞",
                uploads: usage.uploads_this_month,
                maxUploads: usage.max_uploads_per_month ?? "∞",
              })}
            </p>
          ) : null}
        </Card>
      ) : null}
      {error ? (
        <p role="alert" className="mb-3 rounded-lg border border-red-200 bg-red-50 p-2 text-sm text-red-900">
          {error}
        </p>
      ) : null}
      {message ? (
        <p role="status" className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-sm break-all text-emerald-900">
          {message}
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-3">
        {plans.map((plan) => (
          <Card key={plan.code} className="flex flex-col">
            <h2 className="text-base font-semibold text-slate-900">{plan.name}</h2>
            <p className="mt-2 text-2xl font-bold text-slate-900">
              {plan.price_inr === 0 ? t("plans.free") : `₹${plan.price_inr}`}
            </p>
            <p className="text-xs text-slate-600">{plan.billing_period}</p>
            <ul className="mt-3 space-y-1 text-sm text-slate-700">
              <li>{t("plans.membersLimit", { count: plan.max_members })}</li>
              <li>{t("plans.uploadsLimit", { count: plan.max_uploads_per_month })}</li>
            </ul>
            <div className="mt-4">
              {plan.price_inr === 0 ? (
                <p className="text-xs text-slate-600">{t("plans.freeHint")}</p>
              ) : (
                <Button
                  onClick={() => void subscribe(plan.code)}
                  disabled={subscription.isPending}
                >
                  {subscription.isPending ? t("plans.starting") : t("plans.subscribe")}
                </Button>
              )}
            </div>
          </Card>
        ))}
      </div>
      <p className="mt-3 text-xs text-slate-600">{t("plans.testModeNote")}</p>

      {profile ? (
        <BillingForm
          key={
            [
              profile.gstin,
              profile.legal_name,
              profile.billing_address,
              profile.billing_state,
              profile.billing_postal_code,
            ].join("|") || "empty"
          }
          profile={profile}
        />
      ) : null}
    </div>
  );
}
