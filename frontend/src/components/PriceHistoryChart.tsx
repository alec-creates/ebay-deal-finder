import { useMemo, useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { CompStats, ConditionTier, SoldCompPoint } from "../types/api";
import { CONDITION_LABELS, formatCurrency, formatShortDate } from "../utils/format";

interface PriceHistoryChartProps {
  comps: SoldCompPoint[];
  stats: CompStats | null;
  selectedTier: ConditionTier;
}

interface ChartPoint {
  dateLabel: string;
  soldDate: string;
  timestamp: number;
  title: string;
  landedCost: number;
  price: number;
  shippingCost: number;
  source: string;
  isOutlier: boolean;
  cleanPrice: number | null;
  outlierPrice: number | null;
}

export function PriceHistoryChart({ comps, stats, selectedTier }: PriceHistoryChartProps) {
  const [showOutliers, setShowOutliers] = useState(false);

  const tierComps = useMemo(
    () =>
      comps
        .filter((c) => c.condition_tier === selectedTier)
        .sort((a, b) => new Date(a.sold_date).getTime() - new Date(b.sold_date).getTime()),
    [comps, selectedTier],
  );

  const outlierCount = useMemo(() => tierComps.filter((c) => c.is_outlier).length, [tierComps]);

  const data: ChartPoint[] = useMemo(() => {
    const visible = showOutliers ? tierComps : tierComps.filter((c) => !c.is_outlier);
    return visible.map((c) => ({
      dateLabel: formatShortDate(c.sold_date),
      soldDate: c.sold_date,
      timestamp: new Date(c.sold_date).getTime(),
      title: c.title,
      landedCost: c.landed_cost,
      price: c.price,
      shippingCost: c.shipping_cost,
      source: c.source,
      isOutlier: c.is_outlier,
      cleanPrice: c.is_outlier ? null : c.landed_cost,
      outlierPrice: c.is_outlier ? c.landed_cost : null,
    }));
  }, [tierComps, showOutliers]);

  const yDomain = useMemo<[number, number]>(() => {
    const prices = data.map((d) => d.landedCost);
    if (stats) {
      prices.push(stats.p15, stats.p75);
    }
    if (prices.length === 0) return [0, 100];
    const min = Math.min(...prices);
    const max = Math.max(...prices);
    const pad = Math.max((max - min) * 0.15, max * 0.05, 5);
    return [Math.max(0, Math.floor(min - pad)), Math.ceil(max + pad)];
  }, [data, stats]);

  if (tierComps.length === 0) {
    return (
      <div className="flex h-60 items-center justify-center rounded-xl border border-dashed border-slate-300 text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
        No historical sold comps for {CONDITION_LABELS[selectedTier]} yet. Import comps to unlock
        the price-history chart.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3 text-slate-500 dark:text-slate-400">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            Sold Landed Price
          </span>
          {stats && (
            <>
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-4 bg-emerald-400" />
                P25 Target ({formatCurrency(stats.p25)})
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-4 bg-amber-400" />
                Median ({formatCurrency(stats.p50)})
              </span>
            </>
          )}
        </div>
        {outlierCount > 0 && (
          <label className="flex cursor-pointer items-center gap-1.5 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200">
            <input
              type="checkbox"
              checked={showOutliers}
              onChange={(e) => setShowOutliers(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 accent-emerald-500"
            />
            Show {outlierCount} MAD outlier{outlierCount === 1 ? "" : "s"}
          </label>
        )}
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 10, right: 16, left: 4, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.14)" />
            <XAxis
              dataKey="dateLabel"
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              axisLine={{ stroke: "rgba(148, 163, 184, 0.25)" }}
              tickLine={false}
            />
            <YAxis
              domain={yDomain}
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              axisLine={false}
              tickLine={false}
              width={64}
              tickFormatter={(v: number) => `$${v}`}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const pt = payload[0]?.payload as ChartPoint | undefined;
                if (!pt) return null;
                return (
                  <div className="max-w-xs rounded-lg border border-slate-700 bg-slate-950/95 p-3 text-xs text-slate-100 shadow-xl">
                    <div className="font-medium leading-snug text-slate-100">{pt.title}</div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-4 font-mono">
                      <span className="text-sm font-semibold text-emerald-400">
                        {formatCurrency(pt.landedCost)} landed
                      </span>
                      <span className="text-[11px] text-slate-400">{pt.dateLabel}</span>
                    </div>
                    <div className="mt-1 text-[11px] text-slate-400">
                      Base {formatCurrency(pt.price)} + {formatCurrency(pt.shippingCost)} ship ·{" "}
                      {pt.source}
                      {pt.isOutlier ? " · MAD Outlier" : ""}
                    </div>
                  </div>
                );
              }}
            />

            {stats && (
              <ReferenceArea
                y1={stats.p25}
                y2={stats.p75}
                fill="#10b981"
                fillOpacity={0.07}
                ifOverflow="extendDomain"
              />
            )}
            {stats && (
              <ReferenceLine
                y={stats.p50}
                stroke="#f59e0b"
                strokeDasharray="4 4"
                strokeWidth={1.5}
              />
            )}
            {stats && (
              <ReferenceLine
                y={stats.p25}
                stroke="#10b981"
                strokeDasharray="3 3"
                strokeWidth={1.5}
              />
            )}

            <Line
              type="monotone"
              dataKey="cleanPrice"
              stroke="#38bdf8"
              strokeWidth={2}
              dot={{ r: 4, fill: "#38bdf8", strokeWidth: 0 }}
              activeDot={{ r: 6, fill: "#10b981", stroke: "#fff", strokeWidth: 1.5 }}
              connectNulls
            />
            {showOutliers && (
              <Scatter dataKey="outlierPrice" fill="#f43f5e" name="MAD Outlier" />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
