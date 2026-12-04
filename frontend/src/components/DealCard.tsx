import { useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  MapPin,
  ShieldCheck,
  Tag,
} from "lucide-react";
import type { ScoredDeal } from "../types/api";
import {
  CONDITION_LABELS,
  CONFIDENCE_META,
  VERDICT_META,
  formatCurrency,
  formatRuleName,
  formatSignedPct,
} from "../utils/format";

interface DealCardProps {
  deal: ScoredDeal;
  defaultExpanded?: boolean;
}

export function DealCard({ deal, defaultExpanded = false }: DealCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const { listing } = deal;
  const verdict = VERDICT_META[deal.verdict];
  const confidence = CONFIDENCE_META[deal.confidence];
  const acceptsBestOffer = listing.buying_options.includes("BEST_OFFER");

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition-colors hover:border-slate-300 dark:border-slate-800/90 dark:bg-[#0f172a]/90 dark:hover:border-slate-700">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold tracking-wide ${verdict.badgeClass}`}
            >
              {verdict.label}
            </span>
            <span
              className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${confidence.badgeClass}`}
            >
              {confidence.label}
            </span>
            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              {CONDITION_LABELS[listing.condition_tier]}
            </span>
            {acceptsBestOffer && (
              <span className="inline-flex items-center gap-1 rounded-md bg-indigo-500/12 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:text-indigo-300">
                <Tag className="h-3 w-3" />
                Best Offer
              </span>
            )}
            {listing.local_pickup_only && (
              <span
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ${
                  deal.is_local_pickup_within_radius
                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                }`}
              >
                <MapPin className="h-3 w-3" />
                Local Pickup
                {listing.distance_miles !== null ? ` (${listing.distance_miles.toFixed(1)} mi)` : ""}
              </span>
            )}
          </div>

          <h3 className="text-sm font-semibold leading-snug text-slate-900 dark:text-slate-100">
            {listing.title}
          </h3>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
            <span>
              Seller:{" "}
              <strong className="font-medium text-slate-700 dark:text-slate-200">
                {listing.seller.username}
              </strong>{" "}
              ({listing.seller.feedback_percentage.toFixed(1)}%, {listing.seller.feedback_score})
            </span>
            <span>{listing.returns_accepted ? "Returns accepted" : "No returns"}</span>
            <span>Similarity {(deal.similarity_score * 100).toFixed(0)}%</span>
          </div>
        </div>

        {/* Right price + score block */}
        <div className="flex shrink-0 flex-row items-center justify-between gap-4 border-t border-slate-100 pt-3 dark:border-slate-800 sm:flex-col sm:items-end sm:border-t-0 sm:pt-0">
          <div className="sm:text-right">
            <div className="font-mono text-xl font-bold tracking-tight text-slate-900 dark:text-white">
              {formatCurrency(deal.landed_cost)}
            </div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {listing.local_pickup_only
                ? "Local pickup"
                : listing.shipping_cost > 0
                  ? `${formatCurrency(listing.price)} + ${formatCurrency(listing.shipping_cost)} ship`
                  : "Free shipping"}
            </div>
            <div
              className={`mt-0.5 text-xs font-medium ${
                deal.discount_pct >= 15
                  ? "text-emerald-600 dark:text-emerald-400"
                  : deal.discount_pct < 0
                    ? "text-rose-600 dark:text-rose-400"
                    : "text-slate-600 dark:text-slate-300"
              }`}
            >
              {formatSignedPct(deal.discount_pct)}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="w-24">
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-slate-500 dark:text-slate-400">Score</span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {deal.score.toFixed(0)}/100
                </span>
              </div>
              <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
                <div
                  className={`h-full rounded-full ${verdict.barClass}`}
                  style={{ width: `${Math.min(100, Math.max(4, deal.score))}%` }}
                />
              </div>
            </div>

            {listing.item_web_url && (
              <a
                href={listing.item_web_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-slate-700 dark:bg-emerald-600 dark:hover:bg-emerald-500"
              >
                View on eBay
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>
        </div>
      </div>

      {/* Warnings */}
      {deal.warnings.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {deal.warnings.map((w) => (
            <span
              key={w}
              className="inline-flex items-center gap-1 rounded-md border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-800 dark:text-amber-300"
            >
              <AlertTriangle className="h-3 w-3 shrink-0" />
              {w}
            </span>
          ))}
        </div>
      )}

      {/* Transparent Score Breakdown */}
      <div className="mt-3 border-t border-slate-100 pt-2.5 dark:border-slate-800/80">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="flex w-full items-center justify-between text-xs font-medium text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
        >
          <span className="flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
            Score Breakdown ({deal.rule_breakdown.length} rule
            {deal.rule_breakdown.length === 1 ? "" : "s"} evaluated · Target{" "}
            {formatCurrency(deal.target_price)})
          </span>
          {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>

        {expanded && (
          <div className="mt-2.5 space-y-1.5 rounded-lg bg-slate-50 p-3 text-xs dark:bg-slate-950/70">
            {deal.rule_breakdown.map((item, idx) => (
              <div
                key={`${item.rule}-${idx}`}
                className="flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <span className="font-mono text-[11px] font-medium text-slate-700 dark:text-slate-200">
                    {formatRuleName(item.rule)}
                  </span>
                  <span className="ml-2 text-[11px] text-slate-500 dark:text-slate-400">
                    {item.detail}
                  </span>
                </div>
                <span
                  className={`shrink-0 font-mono text-[11px] font-semibold ${
                    item.delta > 0
                      ? "text-emerald-600 dark:text-emerald-400"
                      : item.delta < 0
                        ? "text-rose-600 dark:text-rose-400"
                        : "text-slate-500 dark:text-slate-400"
                  }`}
                >
                  {item.delta > 0 ? `+${item.delta.toFixed(1)}` : item.delta.toFixed(1)}
                </span>
              </div>
            ))}
            <div className="mt-2 flex items-center justify-between border-t border-slate-200 pt-2 font-mono text-[11px] dark:border-slate-800">
              <span className="text-slate-500 dark:text-slate-400">
                Clamped Final Score ({deal.scorer_name})
              </span>
              <span className="font-semibold text-slate-900 dark:text-white">
                {deal.score.toFixed(1)} / 100
              </span>
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
