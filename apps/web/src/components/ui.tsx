import type { TFunction } from "i18next";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, errorCode, errorMessage } from "../lib/api";
import type { Citation, Severity } from "../lib/types";

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5 ${className}`}>
      {children}
    </section>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div>
        <h1 className="text-xl font-bold text-slate-900 sm:text-2xl">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-slate-600">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}

export function LoadingState({ label }: { label?: string }) {
  const { t } = useTranslation();
  return (
    <div role="status" className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">
      {label ?? t("app.loading")}
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4 text-sm text-slate-700">
      <p className="font-medium">{title}</p>
      {hint ? <p className="mt-1 text-slate-600">{hint}</p> : null}
    </div>
  );
}

export function errorText(error: unknown, t: TFunction): string {
  const code = errorCode(error);
  if (code === "NETWORK_ERROR") {
    return t("errors.network");
  }
  return t(`errors.${code}`, { defaultValue: t("errors.DEFAULT") });
}

export function ErrorState({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  const code = errorCode(error);
  const message = errorMessage(error);
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <p className="font-semibold">{t("app.errorTitle")}</p>
      <p className="mt-1">{errorText(error, t)}</p>
      {message ? <p className="mt-1 break-words text-xs text-red-800">{message}</p> : null}
      {error instanceof ApiError && error.requestId ? (
        <p className="mt-1 text-xs text-red-700">Request id: {error.requestId}</p>
      ) : null}
      {code !== "DEFAULT" ? <p className="mt-1 text-xs text-red-700">Code: {code}</p> : null}
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-sm font-medium text-red-900 hover:bg-red-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600"
        >
          {t("app.retry")}
        </button>
      ) : null}
    </div>
  );
}

const FLAG_STYLES: Record<string, string> = {
  normal: "border-emerald-300 bg-emerald-50 text-emerald-900",
  borderline: "border-amber-300 bg-amber-50 text-amber-900",
  high: "border-orange-300 bg-orange-50 text-orange-900",
  low: "border-sky-300 bg-sky-50 text-sky-900",
  critical: "border-red-300 bg-red-50 text-red-900",
  critical_low: "border-red-300 bg-red-50 text-red-900",
  critical_high: "border-red-300 bg-red-50 text-red-900",
  unknown: "border-slate-300 bg-slate-50 text-slate-700",
};

const FLAG_SYMBOLS: Record<string, string> = {
  normal: "✓",
  borderline: "!",
  high: "▲",
  low: "▼",
  critical: "‼",
  critical_low: "‼",
  critical_high: "‼",
  unknown: "?",
};

export function FlagBadge({ flag }: { flag: string | null | undefined }) {
  const { t } = useTranslation();
  const key = flag && flag in FLAG_STYLES ? flag : "unknown";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${FLAG_STYLES[key]}`}
    >
      <span aria-hidden="true">{FLAG_SYMBOLS[key]}</span>
      {t(`labFlags.${key}`)}
    </span>
  );
}

const SEVERITY_STYLES: Record<Severity, string> = {
  none: "border-slate-300 bg-slate-50 text-slate-700",
  info: "border-sky-300 bg-sky-50 text-sky-900",
  low: "border-sky-300 bg-sky-50 text-sky-900",
  moderate: "border-amber-300 bg-amber-50 text-amber-900",
  high: "border-orange-300 bg-orange-50 text-orange-900",
  critical: "border-red-300 bg-red-50 text-red-900",
};

const SEVERITY_SYMBOLS: Record<Severity, string> = {
  none: "○",
  info: "i",
  low: "▼",
  moderate: "!",
  high: "▲",
  critical: "‼",
};

export function SeverityBadge({ severity }: { severity: Severity | string }) {
  const { t } = useTranslation();
  const key = (severity in SEVERITY_STYLES ? severity : "none") as Severity;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${SEVERITY_STYLES[key]}`}
    >
      <span aria-hidden="true">{SEVERITY_SYMBOLS[key]}</span>
      {t(`safety.${key}`)}
    </span>
  );
}

const STATUS_STYLES: Record<string, string> = {
  uploaded: "border-sky-300 bg-sky-50 text-sky-900",
  processing: "border-amber-300 bg-amber-50 text-amber-900",
  extracted: "border-emerald-300 bg-emerald-50 text-emerald-900",
  needs_confirmation: "border-orange-300 bg-orange-50 text-orange-900",
  failed: "border-red-300 bg-red-50 text-red-900",
  reviewed: "border-emerald-300 bg-emerald-50 text-emerald-900",
};

export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  const labelKey = `member.${status}`;
  const label = t(labelKey, { defaultValue: status });
  const style = STATUS_STYLES[status] ?? "border-slate-300 bg-slate-50 text-slate-700";
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}

export function GuidanceNote() {
  const { t } = useTranslation();
  return (
    <p
      role="note"
      className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
    >
      {t("common.guidance")}
    </p>
  );
}

export function CitationDetails({ citations }: { citations: Citation[] }) {
  const { t } = useTranslation();
  if (!citations || citations.length === 0) {
    return (
      <p className="text-xs text-slate-600">
        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
          {t("common.generalInfo")}
        </span>
      </p>
    );
  }
  return (
    <details className="mt-2 text-xs text-slate-700">
      <summary className="cursor-pointer rounded font-medium text-arogya-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600">
        {t("common.citations")} ({citations.length})
      </summary>
      <ul className="mt-2 space-y-2">
        {citations.map((citation) => (
          <li key={citation.chunk_id} className="rounded-lg border border-slate-200 bg-slate-50 p-2">
            <p className="font-medium text-slate-900">{citation.title || citation.source || citation.chunk_id}</p>
            {citation.snippet ? <p className="mt-1 text-slate-700">{citation.snippet}</p> : null}
            <p className="mt-1 text-slate-500">
              {citation.source ? `${citation.source} · ` : ""}
              {citation.chunk_id}
            </p>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function Button({
  children,
  type = "button",
  onClick,
  disabled,
  variant = "primary",
  className = "",
  ariaLabel,
}: {
  children: ReactNode;
  type?: "button" | "submit";
  onClick?: () => void;
  disabled?: boolean;
  variant?: "primary" | "secondary" | "danger";
  className?: string;
  ariaLabel?: string;
}) {
  const styles =
    variant === "primary"
      ? "bg-arogya-700 text-white hover:bg-arogya-800 focus-visible:ring-arogya-600"
      : variant === "danger"
        ? "border border-red-300 bg-white text-red-800 hover:bg-red-50 focus-visible:ring-red-600"
        : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 focus-visible:ring-slate-500";
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      aria-label={ariaLabel}
      className={`inline-flex items-center justify-center rounded-lg px-3 py-2 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-60 ${styles} ${className}`}
    >
      {children}
    </button>
  );
}
