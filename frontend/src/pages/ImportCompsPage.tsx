import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { CheckCircle2, FileSpreadsheet, Loader2, Upload } from "lucide-react";
import { api } from "../api/client";
import type {
  ConditionTier,
  ImportCompsResponse,
  StoredCompItem,
} from "../types/api";
import { CONDITION_LABELS, formatCurrency, formatShortDate } from "../utils/format";

const SAMPLE_CSV = `title,price,shipping,condition,sold_date
Sony A7 IV Mirrorless Body Used Clean,1680,15,Used,2026-11-18
Sony Alpha a7 IV 33MP Full Frame Body,1725,0,Used,2026-11-22
Sony A7 IV Body Low Shutter Count,1790,10,Used,2026-11-26
Sony A7IV Body Only Tested Working,1650,20,Used,2026-11-29
Sony A7 IV Body w/ Battery & Strap,1710,0,Used,2026-12-01`;

interface ImportCompsPageProps {
  onToast: (message: string, kind?: "success" | "error") => void;
}

export function ImportCompsPage({ onToast }: ImportCompsPageProps) {
  const [mode, setMode] = useState<"prices" | "csv">("prices");
  const [query, setQuery] = useState("");
  const [conditionTier, setConditionTier] = useState<ConditionTier>("used");
  const [pricesText, setPricesText] = useState("");
  const [csvText, setCsvText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [lastImport, setLastImport] = useState<ImportCompsResponse | null>(null);

  const [storedComps, setStoredComps] = useState<StoredCompItem[]>([]);
  const [storedQueries, setStoredQueries] = useState<{ query_key: string; count: number }[]>([]);
  const [filterQuery, setFilterQuery] = useState("");
  const [loadingStored, setLoadingStored] = useState(true);

  const loadStored = useCallback(async (q?: string) => {
    setLoadingStored(true);
    try {
      const res = await api.listComps(q);
      setStoredComps(res.comps);
      setStoredQueries(res.queries);
    } catch {
      // handled gracefully
    } finally {
      setLoadingStored(false);
    }
  }, []);

  useEffect(() => {
    void loadStored();
  }, [loadStored]);

  const handleCsvFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setCsvText(text);
    onToast(`Loaded ${file.name} (${text.split("\n").length - 1} rows).`);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSubmitting(true);
    try {
      const res = await api.importComps(
        mode === "prices"
          ? {
              query: query.trim(),
              mode: "prices",
              prices_text: pricesText,
              condition_tier: conditionTier,
            }
          : {
              query: query.trim(),
              mode: "csv",
              csv_text: csvText,
            },
      );
      setLastImport(res);
      onToast(
        `Imported ${res.imported_count} sold comp${res.imported_count === 1 ? "" : "s"} for "${res.normalized_query}".`,
      );
      setFilterQuery(res.query_key);
      await loadStored(res.query_key);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Import failed.", "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">
          Import Sold Comps
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Seed local comparable sales from eBay Terapeak / Product Research CSV exports or paste
          landed sale prices directly into SQLite.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Import Form */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90 xl:col-span-6">
          <div className="flex gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
            <button
              type="button"
              onClick={() => setMode("prices")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                mode === "prices"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
              }`}
            >
              Paste Landed Prices
            </button>
            <button
              type="button"
              onClick={() => setMode("csv")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                mode === "csv"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
              }`}
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              CSV Upload / Paste
            </button>
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-4">
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Target Query / Item
              </span>
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. Sony A7 IV or 32GB DDR5 6000 CL30 RAM"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            {mode === "prices" ? (
              <>
                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    Condition Bucket
                  </span>
                  <select
                    value={conditionTier}
                    onChange={(e) => setConditionTier(e.target.value as ConditionTier)}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                  >
                    <option value="used">Used</option>
                    <option value="open_box_refurb">Open Box / Refurbished</option>
                    <option value="new">New</option>
                    <option value="for_parts">For Parts</option>
                  </select>
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    Sold Landed Prices (comma, space, or newline separated)
                  </span>
                  <textarea
                    rows={5}
                    required
                    value={pricesText}
                    onChange={(e) => setPricesText(e.target.value)}
                    placeholder="1680, 1725, 1790, 1650, 1710"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 p-3 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>
              </>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800">
                    <Upload className="h-3.5 w-3.5" />
                    Choose CSV File
                    <input
                      type="file"
                      accept=".csv,text/csv"
                      onChange={(e) => void handleCsvFile(e)}
                      className="hidden"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      if (!query.trim()) setQuery("Sony A7 IV");
                      setCsvText(SAMPLE_CSV);
                    }}
                    className="text-xs font-medium text-emerald-600 hover:underline dark:text-emerald-400"
                  >
                    Load Example CSV
                  </button>
                </div>

                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    CSV Content (columns: title, price, shipping, condition, sold_date)
                  </span>
                  <textarea
                    rows={7}
                    required
                    value={csvText}
                    onChange={(e) => setCsvText(e.target.value)}
                    placeholder={SAMPLE_CSV}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 p-3 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>
              </>
            )}

            <button
              type="submit"
              disabled={submitting || !query.trim()}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-emerald-600/20 hover:bg-emerald-500 disabled:opacity-50"
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Upload className="h-4 w-4" />
              )}
              Import Sold Comps
            </button>
          </form>

          {lastImport && (
            <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-800 dark:text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                Imported {lastImport.imported_count} comp
                {lastImport.imported_count === 1 ? "" : "s"} for &ldquo;
                {lastImport.normalized_query}&rdquo;
              </div>
              {Object.entries(lastImport.comp_stats_by_condition).map(([tier, st]) =>
                st ? (
                  <div
                    key={tier}
                    className="mt-1.5 font-mono text-[11px] text-emerald-900/90 dark:text-emerald-200/90"
                  >
                    {CONDITION_LABELS[tier as ConditionTier]}: n={st.sample_size} · P25{" "}
                    {formatCurrency(st.p25)} · Median {formatCurrency(st.p50)} · P75{" "}
                    {formatCurrency(st.p75)}
                  </div>
                ) : null,
              )}
            </div>
          )}
        </section>

        {/* Stored Comps Table */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90 xl:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Local SQLite Sold History
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Manual imports and observe-to-end auction closes stored locally.
              </p>
            </div>
            {storedQueries.length > 0 && (
              <select
                value={filterQuery}
                onChange={(e) => {
                  setFilterQuery(e.target.value);
                  void loadStored(e.target.value);
                }}
                aria-label="Filter stored comps by query"
                className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="">All Queries ({storedComps.length})</option>
                {storedQueries.map((q) => (
                  <option key={q.query_key} value={q.query_key}>
                    {q.query_key} ({q.count})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="mt-4 overflow-x-auto">
            {loadingStored ? (
              <div className="flex items-center justify-center py-12 text-xs text-slate-500">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Loading stored comps...
              </div>
            ) : storedComps.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                No manual or observed sold comps stored in SQLite yet. Import prices or a Terapeak
                CSV on the left to build your local history.
              </div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-[11px] text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Title / Query</th>
                    <th className="py-2 pr-3 font-medium">Condition</th>
                    <th className="py-2 pr-3 font-medium text-right">Landed</th>
                    <th className="py-2 font-medium text-right">Date</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                  {storedComps.slice(0, 25).map((comp, i) => (
                    <tr key={`${comp.query_key}-${comp.title}-${i}`}>
                      <td className="max-w-[220px] truncate py-2 pr-3">
                        <div className="truncate font-medium text-slate-800 dark:text-slate-200">
                          {comp.title}
                        </div>
                        <div className="font-mono text-[10px] text-slate-400">
                          {comp.query_key} · {comp.source}
                        </div>
                      </td>
                      <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">
                        {CONDITION_LABELS[comp.condition_tier]}
                      </td>
                      <td className="py-2 pr-3 text-right font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                        {formatCurrency(comp.landed_cost)}
                      </td>
                      <td className="py-2 text-right font-mono text-slate-500 dark:text-slate-400">
                        {formatShortDate(comp.sold_date)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
