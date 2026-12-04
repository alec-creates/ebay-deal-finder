import { useEffect, useState } from "react";
import { Clock, ExternalLink, Gavel, ShieldAlert } from "lucide-react";
import type { ScoredDeal } from "../types/api";
import {
  AUCTION_STAGE_META,
  VERDICT_META,
  formatCountdown,
  formatCurrency,
  formatRuleName,
} from "../utils/format";

interface AuctionCardProps {
  deal: ScoredDeal;
}

export function AuctionCard({ deal }: AuctionCardProps) {
  const [nowMs, setNowMs] = useState(() => Date.now());
  const { listing, auction_eval: ae } = deal;

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  if (!ae) return null;

  const stageMeta = AUCTION_STAGE_META[ae.stage];
  const verdict = VERDICT_META[deal.verdict];
  const countdown = formatCountdown(listing.item_end_date, nowMs);
  const headroom = Math.max(0, ae.max_recommended_bid - (listing.current_bid ?? listing.price));

  return (
    <article className="rounded-xl border border-amber-500/30 bg-gradient-to-br from-amber-500/6 via-white to-white p-4 shadow-xs dark:border-amber-500/30 dark:from-amber-500/8 dark:via-[#0f172a] dark:to-[#0f172a]">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${stageMeta.cls}`}
            >
              <Clock className="h-3 w-3" />
              {stageMeta.label}
            </span>
            <span
              className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold ${verdict.badgeClass}`}
            >
              {verdict.label} · {deal.score.toFixed(0)}/100
            </span>
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">
              <Gavel className="h-3 w-3" />
              {listing.bid_count} bid{listing.bid_count === 1 ? "" : "s"}
            </span>
            {listing.reserve_price_met === false && (
              <span className="inline-flex items-center gap-1 rounded-md bg-rose-500/15 px-2 py-0.5 text-[11px] text-rose-700 dark:text-rose-300">
                <ShieldAlert className="h-3 w-3" />
                Reserve Not Met
              </span>
            )}
          </div>

          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            {listing.title}
          </h3>

          <p className="text-xs text-slate-600 dark:text-slate-400">{ae.reason}</p>

          {deal.applied_rules.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {deal.applied_rules.map((r) => (
                <span
                  key={r}
                  className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-slate-800/80 dark:text-slate-400"
                >
                  {formatRuleName(r)}
                </span>
              ))}
            </div>
          )}
        </div>

        {/* Metrics & Max Recommended Bid */}
        <div className="grid shrink-0 grid-cols-3 gap-2.5 sm:gap-3 lg:w-[390px]">
          <div className="rounded-lg border border-slate-200 bg-white/80 p-2.5 dark:border-slate-800 dark:bg-slate-950/70">
            <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
              Time Left
            </div>
            <div
              className={`mt-1 font-mono text-sm font-bold ${
                ae.minutes_remaining <= 10
                  ? "text-rose-600 dark:text-rose-400"
                  : "text-amber-600 dark:text-amber-300"
              }`}
            >
              {countdown}
            </div>
            <div className="mt-0.5 text-[10px] text-slate-500">Live timer</div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white/80 p-2.5 dark:border-slate-800 dark:bg-slate-950/70">
            <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
              Current Bid
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-slate-900 dark:text-white">
              {formatCurrency(ae.current_landed_bid)}
            </div>
            <div className="mt-0.5 text-[10px] text-slate-500">
              {listing.shipping_cost > 0
                ? `+${formatCurrency(listing.shipping_cost)} ship`
                : "Free / pickup"}
            </div>
          </div>

          <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-2.5">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
              Max Rec. Bid
            </div>
            <div className="mt-1 font-mono text-sm font-bold text-emerald-700 dark:text-emerald-300">
              {formatCurrency(ae.max_recommended_bid)}
            </div>
            <div className="mt-0.5 text-[10px] text-emerald-700/80 dark:text-emerald-300/75">
              +{formatCurrency(headroom)} room
            </div>
          </div>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/70 pt-2.5 text-xs dark:border-slate-800/80">
        <span className="text-slate-500 dark:text-slate-400">
          Seller: <strong className="text-slate-700 dark:text-slate-200">{listing.seller.username}</strong>{" "}
          ({listing.seller.feedback_percentage.toFixed(1)}%) · Comp Median{" "}
          {formatCurrency(deal.median_price)}
        </span>
        {listing.item_web_url && (
          <a
            href={listing.item_web_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1 font-medium text-amber-800 transition-colors hover:bg-amber-500/25 dark:text-amber-200"
          >
            Open Auction on eBay
            <ExternalLink className="h-3 w-3" />
          </a>
        )}
      </div>
    </article>
  );
}
