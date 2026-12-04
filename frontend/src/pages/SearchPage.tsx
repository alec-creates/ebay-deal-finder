import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  ArrowUpRight,
  BookmarkPlus,
  Check,
  Compass,
  Gavel,
  Loader2,
  MapPin,
  Search,
  ShoppingBag,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { api } from "../api/client";
import { AuctionCard } from "../components/AuctionCard";
import { DealCard } from "../components/DealCard";
import { PriceHistoryChart } from "../components/PriceHistoryChart";
import type { CheckResponse, ConditionTier } from "../types/api";
import {
  CATEGORY_LABELS,
  CONDITION_LABELS,
  CONFIDENCE_META,
  formatCurrency,
  formatRuleName,
} from "../utils/format";

const EXAMPLE_QUERIES = [
  "32GB DDR5 6000 CL30 RAM",
  "NA Miata hardtops",
  "Arc'teryx Atom LT jacket M",
  "NA01-R1-810",
];

interface SearchPageProps {
  initialQuery?: string;
  defaultZip: string;
  defaultRadius: number;
  onWatchCreated: () => void;
  onToast: (message: string, kind?: "success" | "error") => void;
}

export function SearchPage({
  initialQuery,
  defaultZip,
  defaultRadius,
  onWatchCreated,
  onToast,
}: SearchPageProps) {
  const [query, setQuery] = useState(initialQuery || EXAMPLE_QUERIES[0]);
  const [zipCode, setZipCode] = useState("");
  const [radiusMiles, setRadiusMiles] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [showFilters, setShowFilters] = useState(false);

  const [report, setReport] = useState<CheckResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [savingWatch, setSavingWatch] = useState(false);
  const [savedWatch, setSavedWatch] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedTier, setSelectedTier] = useState<ConditionTier>("used");

  const runSearch = async (targetQuery: string) => {
    const trimmed = targetQuery.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    setSavedWatch(false);
    try {
      const result = await api.runCheck({
        query: trimmed,
        zip_code: zipCode.trim() || undefined,
        radius_miles: radiusMiles.trim() ? Number(radiusMiles) : undefined,
        manual_max_landed: maxPrice.trim() ? Number(maxPrice) : undefined,
      });
      setReport(result);
      const availableTiers = Object.keys(result.comp_stats_by_condition) as ConditionTier[];
      if (availableTiers.includes("used")) {
        setSelectedTier("used");
      } else if (availableTiers.length > 0) {
        setSelectedTier(availableTiers[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate query.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const startQuery = initialQuery || EXAMPLE_QUERIES[0];
    setQuery(startQuery);
    void runSearch(startQuery);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runSearch(query);
  };

  const handleSaveWatch = async () => {
    if (!report) return;
    setSavingWatch(true);
    try {
      await api.createWatch({
        raw_query: report.spec.raw_query,
        priority: "normal",
        manual_max_landed: maxPrice.trim() ? Number(maxPrice) : null,
        zip_code: report.zip_code,
        radius_miles: report.radius_miles,
      });
      setSavedWatch(true);
      onWatchCreated();
      onToast(`Added "${report.spec.raw_query}" to your watchlist.`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Could not create watch.", "error");
    } finally {
      setSavingWatch(false);
    }
  };

  const { binDeals, auctionDeals } = useMemo(() => {
    if (!report) return { binDeals: [], auctionDeals: [] };
    const bin = report.scored_deals.filter((d) => d.listing.buying_options.includes("FIXED_PRICE"));
    const auc = report.scored_deals.filter(
      (d) => d.auction_eval !== null || d.listing.buying_options.includes("AUCTION"),
    );
    return { binDeals: bin, auctionDeals: auc };
  }, [report]);

  const availableTiers = useMemo(() => {
    if (!report) return [];
    return Object.keys(report.comp_stats_by_condition) as ConditionTier[];
  }, [report]);

  const activeStats = report?.comp_stats_by_condition[selectedTier] ?? null;

  return (
    <div className="space-y-6">
      {/* Header + Search Bar */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">
              Deal Check &amp; Market Comps
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Enter an OEM part number, hardware spec, garment + size, or search idea for
              outlier-cleaned comps and landed-cost verdicts.
            </p>
          </div>
          <div className="flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
            <MapPin className="h-3.5 w-3.5 text-emerald-500" />
            <span>
              Default ZIP <strong className="font-mono">{defaultZip}</strong> · {defaultRadius} mi
              radius
            </span>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder='Try "32GB DDR5 6000 CL30 RAM", "NA Miata hardtops", or "NA01-R1-810"'
                aria-label="Search query"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 py-2.5 pr-4 pl-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950/80 dark:text-slate-100 dark:focus:border-emerald-500"
              />
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setShowFilters((v) => !v)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2.5 text-xs font-medium transition-colors ${
                  showFilters
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "border-slate-300 text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Overrides
              </button>
              <button
                type="submit"
                disabled={loading || !query.trim()}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm shadow-emerald-600/20 transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                {loading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Search className="h-4 w-4" />
                )}
                Check Deals
              </button>
            </div>
          </div>

          {showFilters && (
            <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60 sm:grid-cols-3">
              <label className="block text-xs">
                <span className="text-slate-500 dark:text-slate-400">Override ZIP</span>
                <input
                  type="text"
                  value={zipCode}
                  onChange={(e) => setZipCode(e.target.value)}
                  placeholder={defaultZip}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-900"
                />
              </label>
              <label className="block text-xs">
                <span className="text-slate-500 dark:text-slate-400">Pickup Radius (mi)</span>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={radiusMiles}
                  onChange={(e) => setRadiusMiles(e.target.value)}
                  placeholder={String(defaultRadius)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-900"
                />
              </label>
              <label className="block text-xs">
                <span className="text-slate-500 dark:text-slate-400">Manual Max Landed ($)</span>
                <input
                  type="number"
                  min={1}
                  step="0.01"
                  value={maxPrice}
                  onChange={(e) => setMaxPrice(e.target.value)}
                  placeholder="Auto (P25 comp)"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-900"
                />
              </label>
            </div>
          )}

          {/* Quick Example Chips */}
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-xs">
            <span className="text-slate-400 dark:text-slate-500">Try:</span>
            {EXAMPLE_QUERIES.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => {
                  setQuery(example);
                  void runSearch(example);
                }}
                className={`rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  query.toLowerCase() === example.toLowerCase()
                    ? "border-emerald-500/40 bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                    : "border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300 hover:text-slate-900 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-slate-700"
                }`}
              >
                {example}
              </button>
            ))}
          </div>
        </form>
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-700 dark:text-rose-300"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {report && (
        <>
          {/* Normalized Query Card */}
          <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Normalized Query
                  </span>
                  <span className="rounded-md bg-indigo-500/12 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300">
                    {CATEGORY_LABELS[report.spec.category]}
                  </span>
                  {report.spec.local_pickup_preferred && (
                    <span className="rounded-md bg-emerald-500/12 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                      Local Pickup Preferred ({report.zip_code}, {report.radius_miles} mi)
                    </span>
                  )}
                </div>

                <div className="font-mono text-base font-semibold text-slate-900 dark:text-white">
                  {report.spec.normalized_query}
                </div>

                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  {report.spec.part_numbers.map((pn) => (
                    <span
                      key={pn}
                      className="rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono text-sky-700 dark:text-sky-300"
                    >
                      PN: {pn}
                    </span>
                  ))}
                  {Object.entries(report.spec.specs).map(([k, v]) => (
                    <span
                      key={k}
                      className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-slate-700 dark:border-slate-700 dark:bg-slate-800/80 dark:text-slate-200"
                    >
                      {k}: {v}
                    </span>
                  ))}
                  {report.spec.exclude_keywords.slice(0, 6).map((kw) => (
                    <span
                      key={kw}
                      className="rounded-md border border-rose-500/20 bg-rose-500/8 px-2 py-0.5 font-mono text-rose-700 dark:text-rose-300"
                    >
                      -{kw}
                    </span>
                  ))}
                </div>

                {report.spec.matched_rules.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                    <span>Rules fired:</span>
                    {report.spec.matched_rules.map((rule) => (
                      <span
                        key={rule}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                      >
                        {formatRuleName(rule)}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={handleSaveWatch}
                disabled={savingWatch || savedWatch}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-800 transition-colors hover:border-emerald-500/40 hover:bg-emerald-500/10 hover:text-emerald-700 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:text-emerald-300"
              >
                {savedWatch ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-500" />
                    Saved to Watchlist
                  </>
                ) : savingWatch ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <BookmarkPlus className="h-3.5 w-3.5" />
                    Save as Watch
                  </>
                )}
              </button>
            </div>
          </section>

          {/* Price-High Tip Banner */}
          {report.price_high_tip && (
            <section className="rounded-2xl border border-amber-500/35 bg-amber-500/8 p-5 dark:bg-amber-500/10">
              <div className="flex items-start gap-3">
                <TrendingUp className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" />
                <div className="min-w-0 flex-1 space-y-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-bold text-amber-900 dark:text-amber-200">
                      Active Supply Overpriced (+{report.price_high_tip.premium_pct.toFixed(1)}% vs
                      Median)
                    </h2>
                    <span className="rounded-full bg-amber-500/20 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-900 dark:text-amber-200">
                      Floor {formatCurrency(report.price_high_tip.active_floor)} vs Median{" "}
                      {formatCurrency(report.price_high_tip.comp_median)}
                    </span>
                  </div>
                  <p className="text-xs leading-relaxed text-amber-900/90 dark:text-amber-100/90">
                    {report.price_high_tip.summary}
                  </p>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-amber-900/85 dark:text-amber-200/85">
                    {report.price_high_tip.recommendations.map((rec) => (
                      <li key={rec}>{rec}</li>
                    ))}
                  </ul>
                  {report.price_high_tip.best_offer_candidates.length > 0 && (
                    <div className="pt-1">
                      <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-800 dark:text-amber-300">
                        Best Offer Targets
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {report.price_high_tip.best_offer_candidates.map((cand) => (
                          <a
                            key={cand.url + cand.title}
                            href={cand.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="flex items-center justify-between gap-2 rounded-lg border border-amber-500/25 bg-white/70 px-3 py-2 text-xs transition-colors hover:bg-white dark:bg-slate-950/60 dark:hover:bg-slate-900"
                          >
                            <span className="truncate font-medium text-slate-800 dark:text-slate-100">
                              {cand.title}
                            </span>
                            <span className="shrink-0 font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                              Offer ~{formatCurrency(cand.suggested_offer)}
                            </span>
                          </a>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </section>
          )}

          {/* Comp Stats + Price History Chart */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white">
                  Sold Comps &amp; Price History
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Recency-weighted landed cost percentiles with MAD outlier rejection.
                </p>
              </div>
              {availableTiers.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {availableTiers.map((tier) => (
                    <button
                      key={tier}
                      type="button"
                      onClick={() => setSelectedTier(tier)}
                      className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                        selectedTier === tier
                          ? "bg-emerald-600 text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
                      }`}
                    >
                      {CONDITION_LABELS[tier]} (
                      {report.comp_stats_by_condition[tier]?.sample_size ?? 0})
                    </button>
                  ))}
                </div>
              )}
            </div>

            {activeStats && (
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/8 p-3">
                  <div className="text-[11px] text-emerald-700 dark:text-emerald-300">
                    Steal (P15)
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-emerald-700 dark:text-emerald-300">
                    {formatCurrency(activeStats.p15)}
                  </div>
                </div>
                <div className="rounded-xl border border-teal-500/25 bg-teal-500/8 p-3">
                  <div className="text-[11px] text-teal-700 dark:text-teal-300">
                    Good Target (P25)
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-teal-700 dark:text-teal-300">
                    {formatCurrency(activeStats.p25)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">
                    Median (P50)
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-slate-900 dark:text-white">
                    {formatCurrency(activeStats.p50)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">Upper (P75)</div>
                  <div className="mt-1 font-mono text-lg font-bold text-slate-900 dark:text-white">
                    {formatCurrency(activeStats.p75)}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">
                    Cleaned Sample
                  </div>
                  <div className="mt-1 font-mono text-lg font-bold text-slate-900 dark:text-white">
                    n={activeStats.sample_size}
                  </div>
                  <div className="text-[10px] text-slate-500">
                    {activeStats.outliers_removed} outlier
                    {activeStats.outliers_removed === 1 ? "" : "s"} dropped
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">Confidence</div>
                  <div className="mt-1.5">
                    <span
                      className={`inline-block rounded-md border px-2 py-0.5 text-xs font-semibold ${CONFIDENCE_META[activeStats.confidence].badgeClass}`}
                    >
                      {CONFIDENCE_META[activeStats.confidence].label}
                    </span>
                  </div>
                  <div className="mt-1 text-[10px] text-slate-500">
                    {activeStats.half_life_days}d decay half-life
                  </div>
                </div>
              </div>
            )}

            <div className="mt-5">
              <PriceHistoryChart
                comps={report.sold_comps}
                stats={activeStats}
                selectedTier={selectedTier}
              />
            </div>
          </section>

          {/* Ending-Soon Auctions */}
          {auctionDeals.length > 0 && (
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-white">
                  <Gavel className="h-4 w-4 text-amber-500" />
                  Ending-Soon Auctions ({auctionDeals.length})
                </h2>
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  Alert-only guidance — open on eBay to place manual bids
                </span>
              </div>
              <div className="space-y-3">
                {auctionDeals.map((deal) => (
                  <AuctionCard key={deal.listing.item_id} deal={deal} />
                ))}
              </div>
            </section>
          )}

          {/* Top Buy It Now Deals */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-white">
                <ShoppingBag className="h-4 w-4 text-emerald-500" />
                Top Buy It Now Deals ({binDeals.length})
              </h2>
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Ranked by landed-cost score &amp; risk rules
              </span>
            </div>
            {binDeals.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
                No Buy It Now listings passed the relevance and condition filters for this query.
              </div>
            ) : (
              <div className="space-y-3">
                {binDeals.map((deal, idx) => (
                  <DealCard key={deal.listing.item_id} deal={deal} defaultExpanded={idx === 0} />
                ))}
              </div>
            )}
          </section>

          {/* Alternatives & Cross-Marketplace Links */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {report.alternatives.length > 0 && (
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
                  <Sparkles className="h-4 w-4 text-indigo-500" />
                  Suggested Alternatives
                </h2>
                <div className="mt-3 space-y-2.5">
                  {report.alternatives.map((alt) => (
                    <div
                      key={alt.title}
                      className="flex items-start justify-between gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-950/60"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                          {alt.title}
                        </div>
                        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                          {alt.rationale}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setQuery(alt.query);
                          void runSearch(alt.query);
                        }}
                        className="shrink-0 rounded-lg border border-slate-300 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-emerald-500/40 hover:text-emerald-600 dark:border-slate-700 dark:text-slate-300 dark:hover:text-emerald-300"
                      >
                        Check
                      </button>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {report.external_links.length > 0 && (
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
                  <Compass className="h-4 w-4 text-sky-500" />
                  Cross-Marketplace Links
                </h2>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Category-routed search links pre-filled for {CATEGORY_LABELS[report.spec.category]}
                  .
                </p>
                <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {report.external_links.map((link) => (
                    <a
                      key={link.marketplace}
                      href={link.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/70 px-3.5 py-2.5 text-xs font-medium text-slate-700 transition-colors hover:border-sky-500/40 hover:bg-sky-500/8 hover:text-sky-700 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-200 dark:hover:text-sky-300"
                    >
                      <span>{link.marketplace}</span>
                      <ArrowUpRight className="h-3.5 w-3.5 text-slate-400" />
                    </a>
                  ))}
                </div>
              </section>
            )}
          </div>
        </>
      )}
    </div>
  );
}
