import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Edit3,
  Loader2,
  MapPin,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { ConditionTier, WatchConfig, WatchPriority } from "../types/api";
import {
  CATEGORY_LABELS,
  CONDITION_LABELS,
  PRIORITY_META,
  formatCurrency,
  formatTimestamp,
} from "../utils/format";

const ALL_CONDITIONS: ConditionTier[] = ["new", "open_box_refurb", "used"];

interface WatchlistPageProps {
  defaultZip: string;
  defaultRadius: number;
  onCheckQuery: (query: string) => void;
  onChanged: () => void;
  onToast: (message: string, kind?: "success" | "error") => void;
}

interface WatchFormState {
  raw_query: string;
  manual_max_landed: string;
  priority: WatchPriority;
  condition_tiers: ConditionTier[];
  excludes_text: string;
  zip_code: string;
  radius_miles: string;
}

export function WatchlistPage({
  defaultZip,
  defaultRadius,
  onCheckQuery,
  onChanged,
  onToast,
}: WatchlistPageProps) {
  const [watches, setWatches] = useState<WatchConfig[]>([]);
  const [loading, setLoading] = useState(true);
  const [pollingId, setPollingId] = useState<number | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingWatch, setEditingWatch] = useState<WatchConfig | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState<WatchFormState>({
    raw_query: "",
    manual_max_landed: "",
    priority: "normal",
    condition_tiers: [...ALL_CONDITIONS],
    excludes_text: "",
    zip_code: defaultZip,
    radius_miles: String(defaultRadius),
  });

  const loadWatches = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listWatches(false);
      setWatches(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to load watches.", "error");
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    void loadWatches();
  }, [loadWatches]);

  const openCreateModal = () => {
    setEditingWatch(null);
    setForm({
      raw_query: "",
      manual_max_landed: "",
      priority: "normal",
      condition_tiers: [...ALL_CONDITIONS],
      excludes_text: "",
      zip_code: defaultZip,
      radius_miles: String(defaultRadius),
    });
    setModalOpen(true);
  };

  const openEditModal = (watch: WatchConfig) => {
    setEditingWatch(watch);
    setForm({
      raw_query: watch.raw_query,
      manual_max_landed: watch.manual_max_landed !== null ? String(watch.manual_max_landed) : "",
      priority: watch.priority,
      condition_tiers: watch.condition_tiers.length > 0 ? watch.condition_tiers : [...ALL_CONDITIONS],
      excludes_text: watch.exclude_keywords.join(", "),
      zip_code: watch.zip_code,
      radius_miles: String(watch.radius_miles),
    });
    setModalOpen(true);
  };

  const toggleCondition = (tier: ConditionTier) => {
    setForm((prev) => {
      const exists = prev.condition_tiers.includes(tier);
      if (exists && prev.condition_tiers.length === 1) return prev;
      return {
        ...prev,
        condition_tiers: exists
          ? prev.condition_tiers.filter((t) => t !== tier)
          : [...prev.condition_tiers, tier],
      };
    });
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    const excludes = form.excludes_text
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const parsedMax = form.manual_max_landed.trim() ? Number(form.manual_max_landed) : null;
    const parsedRadius = Number(form.radius_miles) || defaultRadius;

    try {
      if (editingWatch) {
        await api.updateWatch(editingWatch.id, {
          priority: form.priority,
          manual_max_landed: parsedMax,
          clear_manual_max: parsedMax === null,
          condition_tiers: form.condition_tiers,
          exclude_keywords: excludes,
          zip_code: form.zip_code.trim() || defaultZip,
          radius_miles: parsedRadius,
        });
        onToast(`Updated watch #${editingWatch.id}.`);
      } else {
        await api.createWatch({
          raw_query: form.raw_query.trim(),
          priority: form.priority,
          manual_max_landed: parsedMax,
          condition_tiers: form.condition_tiers,
          exclude_keywords: excludes,
          zip_code: form.zip_code.trim() || defaultZip,
          radius_miles: parsedRadius,
        });
        onToast(`Created watch for "${form.raw_query.trim()}".`);
      }
      setModalOpen(false);
      await loadWatches();
      onChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save watch.", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (watch: WatchConfig) => {
    try {
      await api.updateWatch(watch.id, { active: !watch.active });
      onToast(watch.active ? `Paused "${watch.raw_query}".` : `Resumed "${watch.raw_query}".`);
      await loadWatches();
      onChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Could not update watch.", "error");
    }
  };

  const handleDelete = async (watch: WatchConfig) => {
    try {
      await api.deleteWatch(watch.id);
      onToast(`Deleted watch "${watch.raw_query}".`);
      await loadWatches();
      onChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Could not delete watch.", "error");
    }
  };

  const handlePollNow = async (watch: WatchConfig) => {
    setPollingId(watch.id);
    try {
      const res = await api.pollWatch(watch.id);
      onToast(
        res.total_emitted > 0
          ? `Sweep logged ${res.total_emitted} new alert${res.total_emitted === 1 ? "" : "s"} (${res.bin_alerts} BIN, ${res.auction_alerts} auction).`
          : `Sweep complete — no new unalerted deals for "${watch.raw_query}".`,
      );
      await loadWatches();
      onChanged();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Sweep failed.", "error");
    } finally {
      setPollingId(null);
    }
  };

  const activeCount = watches.filter((w) => w.active).length;
  const pausedCount = watches.length - activeCount;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">
            Watchlist
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Manage recurring item watches, target landed prices, condition tiers, polling priority,
            and exclusion rules.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className="inline-flex items-center gap-1.5 self-start rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-emerald-600/20 transition-colors hover:bg-emerald-500"
        >
          <Plus className="h-4 w-4" />
          New Watch
        </button>
      </div>

      {/* Summary Strip */}
      <div className="grid grid-cols-3 gap-3">
        <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800/90 dark:bg-[#0f172a]/90">
          <div className="text-[11px] text-slate-500 dark:text-slate-400">Total Watches</div>
          <div className="mt-1 font-mono text-xl font-bold text-slate-900 dark:text-white">
            {watches.length}
          </div>
        </div>
        <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/8 p-3.5">
          <div className="text-[11px] text-emerald-700 dark:text-emerald-300">Active</div>
          <div className="mt-1 font-mono text-xl font-bold text-emerald-700 dark:text-emerald-300">
            {activeCount}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800/90 dark:bg-[#0f172a]/90">
          <div className="text-[11px] text-slate-500 dark:text-slate-400">Paused</div>
          <div className="mt-1 font-mono text-xl font-bold text-slate-700 dark:text-slate-300">
            {pausedCount}
          </div>
        </div>
      </div>

      {/* Watch Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-16 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading watchlist...
        </div>
      ) : watches.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-10 text-center dark:border-slate-800">
          <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
            No watches saved yet.
          </p>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Create a watch to track Buy It Now price drops and ending-soon auctions automatically.
          </p>
          <button
            type="button"
            onClick={openCreateModal}
            className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
          >
            <Plus className="h-3.5 w-3.5" />
            Create First Watch
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {watches.map((watch) => {
            const prio = PRIORITY_META[watch.priority];
            return (
              <article
                key={watch.id}
                className={`rounded-xl border p-4 transition-colors ${
                  watch.active
                    ? "border-slate-200 bg-white dark:border-slate-800/90 dark:bg-[#0f172a]/90"
                    : "border-slate-200/70 bg-slate-100/70 opacity-75 dark:border-slate-800/60 dark:bg-slate-900/50"
                }`}
              >
                <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          watch.active
                            ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                            : "bg-slate-500/15 text-slate-600 dark:text-slate-400"
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            watch.active ? "bg-emerald-500" : "bg-slate-400"
                          }`}
                        />
                        {watch.active ? "Active" : "Paused"}
                      </span>
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${prio.cls}`}
                      >
                        {prio.label} ({prio.cadence})
                      </span>
                      <span className="rounded-md bg-indigo-500/12 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:text-indigo-300">
                        {CATEGORY_LABELS[watch.spec.category]}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                        #{watch.id}
                      </span>
                    </div>

                    <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                      {watch.raw_query}
                    </h2>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                      <span>
                        Target:{" "}
                        <strong className="font-mono text-emerald-700 dark:text-emerald-300">
                          {watch.manual_max_landed !== null
                            ? `<= ${formatCurrency(watch.manual_max_landed)} landed`
                            : "Auto P25 comp"}
                        </strong>
                      </span>
                      <span className="inline-flex items-center gap-1 text-slate-500 dark:text-slate-400">
                        <MapPin className="h-3.5 w-3.5" />
                        {watch.zip_code} · {watch.radius_miles} mi
                      </span>
                      <span className="text-slate-500 dark:text-slate-400">
                        Last sweep: {formatTimestamp(watch.last_polled_at)}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                      {watch.condition_tiers.map((tier) => (
                        <span
                          key={tier}
                          className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                        >
                          {CONDITION_LABELS[tier]}
                        </span>
                      ))}
                      {watch.exclude_keywords.map((kw) => (
                        <span
                          key={kw}
                          className="rounded-md border border-rose-500/20 bg-rose-500/8 px-2 py-0.5 font-mono text-[11px] text-rose-700 dark:text-rose-300"
                        >
                          -{kw}
                        </span>
                      ))}
                    </div>
                  </div>

                  {/* Action Buttons */}
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onCheckQuery(watch.raw_query)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <Search className="h-3.5 w-3.5" />
                      Check
                    </button>
                    <button
                      type="button"
                      disabled={!watch.active || pollingId === watch.id}
                      onClick={() => void handlePollNow(watch)}
                      className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-500/20 disabled:opacity-45 dark:text-emerald-300"
                    >
                      <RefreshCw
                        className={`h-3.5 w-3.5 ${pollingId === watch.id ? "animate-spin" : ""}`}
                      />
                      Sweep
                    </button>
                    <button
                      type="button"
                      onClick={() => openEditModal(watch)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                      aria-label={`Edit ${watch.raw_query}`}
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleToggleActive(watch)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      {watch.active ? (
                        <>
                          <Pause className="h-3.5 w-3.5" />
                          Pause
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" />
                          Resume
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(watch)}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2.5 py-1.5 text-xs font-medium text-rose-600 hover:bg-rose-500/10 dark:text-rose-400"
                      aria-label={`Delete ${watch.raw_query}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Create / Edit Modal */}
      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="watch-modal-title"
        >
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-[#0f172a]">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
              <h2 id="watch-modal-title" className="text-base font-bold">
                {editingWatch ? `Edit Watch #${editingWatch.id}` : "Create New Watch"}
              </h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg p-1 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSave} className="mt-4 space-y-4">
              <label className="block text-xs">
                <span className="font-medium text-slate-700 dark:text-slate-300">Search Query</span>
                <input
                  type="text"
                  required
                  disabled={Boolean(editingWatch)}
                  value={form.raw_query}
                  onChange={(e) => setForm((f) => ({ ...f, raw_query: e.target.value }))}
                  placeholder="e.g. 32GB DDR5 6000 CL30 RAM"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm disabled:opacity-60 dark:border-slate-700 dark:bg-slate-950"
                />
              </label>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    Max Landed Price ($)
                  </span>
                  <input
                    type="number"
                    min={1}
                    step="0.01"
                    value={form.manual_max_landed}
                    onChange={(e) => setForm((f) => ({ ...f, manual_max_landed: e.target.value }))}
                    placeholder="Leave blank for Auto P25"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    Polling Priority
                  </span>
                  <select
                    value={form.priority}
                    onChange={(e) =>
                      setForm((f) => ({ ...f, priority: e.target.value as WatchPriority }))
                    }
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                  >
                    <option value="hot">Hot (every 10m)</option>
                    <option value="normal">Normal (every 30m)</option>
                    <option value="relaxed">Relaxed (every 120m)</option>
                  </select>
                </label>
              </div>

              <div className="text-xs">
                <span className="font-medium text-slate-700 dark:text-slate-300">
                  Allowed Conditions
                </span>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {ALL_CONDITIONS.map((tier) => {
                    const selected = form.condition_tiers.includes(tier);
                    return (
                      <button
                        key={tier}
                        type="button"
                        onClick={() => toggleCondition(tier)}
                        className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                          selected
                            ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                            : "border-slate-300 text-slate-600 dark:border-slate-700 dark:text-slate-400"
                        }`}
                      >
                        {CONDITION_LABELS[tier]}
                      </button>
                    );
                  })}
                </div>
              </div>

              <label className="block text-xs">
                <span className="font-medium text-slate-700 dark:text-slate-300">
                  Exclude Keywords (comma-separated)
                </span>
                <input
                  type="text"
                  value={form.excludes_text}
                  onChange={(e) => setForm((f) => ({ ...f, excludes_text: e.target.value }))}
                  placeholder="sodimm, ecc, box only, broken"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">ZIP Code</span>
                  <input
                    type="text"
                    value={form.zip_code}
                    onChange={(e) => setForm((f) => ({ ...f, zip_code: e.target.value }))}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>
                <label className="block text-xs">
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    Pickup Radius (mi)
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={form.radius_miles}
                    onChange={(e) => setForm((f) => ({ ...f, radius_miles: e.target.value }))}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                </label>
              </div>

              <div className="flex justify-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  {editingWatch ? "Save Changes" : "Create Watch"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
