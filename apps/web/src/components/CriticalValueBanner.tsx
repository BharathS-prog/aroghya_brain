import { useTranslation } from "react-i18next";

export default function CriticalValueBanner() {
  const { t } = useTranslation();
  return (
    <div
      role="alert"
      data-testid="critical-value-banner"
      className="mb-4 rounded-xl border-2 border-red-500 bg-red-50 p-4 text-red-950"
    >
      <p className="text-base font-bold">{t("critical.banner")}</p>
      <p className="mt-1 text-sm">{t("critical.help")}</p>
    </div>
  );
}

export function isCriticalFlag(flag: string | null | undefined): boolean {
  return flag === "critical" || flag === "critical_low" || flag === "critical_high";
}
