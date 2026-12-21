import { useTranslation } from "react-i18next";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatDate } from "../lib/format";
import type { TrendItem } from "../lib/types";

export default function TrendChart({ trend }: { trend: TrendItem }) {
  const { t, i18n } = useTranslation();
  const language = i18n.language === "ta" ? "ta" : "en";
  const points = [...trend.points]
    .filter((point) => point.value !== null && point.value !== undefined)
    .sort((a, b) => (a.measured_at ?? "").localeCompare(b.measured_at ?? ""));
  const data = points.map((point) => ({
    label: formatDate(point.measured_at, language),
    confirmed: point.confirmed_by_user ? point.value : null,
    unconfirmed: point.confirmed_by_user ? null : point.value,
    value: point.value,
  }));

  const values = points.map((point) => point.value);
  const candidates = [
    ...(trend.normal_low !== null ? [trend.normal_low] : []),
    ...(trend.normal_high !== null ? [trend.normal_high] : []),
    ...values,
  ];
  const minimum = Math.min(...candidates);
  const maximum = Math.max(...candidates);
  const padding = maximum === minimum ? 1 : (maximum - minimum) * 0.15;
  const domain: [number, number] = [minimum - padding, maximum + padding];
  const showBand = trend.normal_low !== null && trend.normal_high !== null;

  if (data.length === 0) {
    return null;
  }

  return (
    <div className="mt-3">
      <div className="h-56 w-full" aria-label={`${trend.test_name} chart`} role="img">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis
              domain={domain}
              tick={{ fontSize: 11 }}
              width={44}
              tickFormatter={(value: number) => String(Number(value.toFixed(2)))}
            />
            <Tooltip
              formatter={(value: number, name: string) => [
                trend.unit ? `${value} ${trend.unit}` : String(value),
                name === "confirmed"
                  ? t("trends.confirmedPoint")
                  : t("trends.unconfirmedPoint"),
              ]}
            />
            {showBand ? (
              <ReferenceArea
                y1={trend.normal_low ?? undefined}
                y2={trend.normal_high ?? undefined}
                fill="#bbf7d6"
                fillOpacity={0.45}
              />
            ) : null}
            <Line
              type="monotone"
              dataKey="confirmed"
              stroke="#15804e"
              strokeWidth={2}
              dot={{ r: 4 }}
              connectNulls
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="unconfirmed"
              stroke="#d97706"
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={{ r: 4 }}
              connectNulls
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        <li className="flex items-center gap-1.5">
          <span aria-hidden="true" className="inline-block h-0.5 w-4 bg-arogya-700" />
          {t("trends.confirmedPoint")}
        </li>
        <li className="flex items-center gap-1.5">
          <span aria-hidden="true" className="inline-block h-0.5 w-4 border-t-2 border-dashed border-amber-600" />
          {t("trends.unconfirmedPoint")}
        </li>
        {showBand ? (
          <li className="flex items-center gap-1.5">
            <span aria-hidden="true" className="inline-block h-3 w-4 rounded-sm bg-arogya-200" />
            {t("trends.normalRange")}
          </li>
        ) : null}
      </ul>
    </div>
  );
}
