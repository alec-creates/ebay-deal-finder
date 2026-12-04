import { useCallback, useEffect, useState } from "react";
import {
  Bell,
  CheckCircle2,
  ExternalLink,
  Gavel,
  Loader2,
  ShoppingBag,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { api } from "../api/client";
import type { AlertItem, AlertOutcome, AlertsSummary, FeedbackVote } from "../types/api";
import {
  OUTCOME_LABELS,
  VERDICT_META,
  formatCurrency,
  formatSignedPct,
  formatTimestamp,
} from "../utils/format";

const OUTCOMES: AlertOutcome[] = ["bought", "passed", "missed", "bad_match"];

interface AlertsPageProps {
  onUpdated: () => void;
  onToast: (message: string, kind?: "success" | "error") => void;
}

export function AlertsPage({ onUpdated, onToast }: AlertsPageProps) {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [summary, setSummary] = useState<AlertsSummary>({
    total: 0,
    labeled: 0,
    thumbs_up: 0,
    thumbs_down: 0,
    outcomes: {},
  });
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<"all" | "labeled" | "auctions" | "steals">("all");
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    try {
      const params =
        filter === "labeled"
          ? { labeled_only: true }
          : filter === "steals"
            ? { verdict: "steal" }
            : undefined;
      const data = await api.listAlerts(params);
      const list =
        filter === "auctions"
          ? data.alerts.filter((a) => a.alert_type.startsWith("auction"))
          : data.alerts;
      setAlerts(list);
      setSummary(data.summary);
      const nextNotes: Record<number, string> = {};
      for (const item of list) {
        if (item.feedback_note) nextNotes[item.id] = item.feedback_note;
      }
      setNotes((prev) => ({ ...nextNotes, ...prev }));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to load alerts.", "error");
    } finally {
      setLoading(false);
    }
  }, [filter, onToast]);

  useEffect(() => {
    void loadAlerts();
  }, [loadAlerts]);

  const handleFeedback = async (alertId: number, vote: FeedbackVote) => {
    setBusyId(alertId);
    try {
      const updated = await api.recordFeedback(alertId, vote, notes[alertId]);
      setAlerts((prev) => prev.map((a) => (a.id === alertId ? updated : a)));
      onToast(vote === "thumbs_up" ? "Marked as Good Deal." : "Marked as Bad Deal.");
      onUpdated();
      await loadAlerts();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Could not save feedback.", "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleOutcome = async (alertId: number, outcome: AlertOutcome) => {
    setBusyId(alertId);
    try {
      const updated = await api.recordOutcome(alertId, outcome, notes[alertId]);
      setAlerts((prev) => prev.map((a) => (a.id === alertId ? updated : a)));
      onToast(`Logged outcome: ${OUTCOME_LABELS[outcome]}.`);
      onUpdated();
      await loadAlerts();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Could not save outcome.", "error");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">
            Alerts Feed &amp; Feedback Log
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Review emitted Buy It Now and ending-auction alerts. Good/Bad votes and outcomes enrich
            your local training dataset.
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["all", "All"],
              ["steals", "Steals"],
              ["auctions", "Auctions"],
              ["labeled", "Labeled"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setFilter(key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                filter === key
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-200/80 text-slate-700 hover:bg-slate-300/80 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800/90 dark:bg-[#0f172a]/90">
          <div className="text-[11px] text-slate-500 dark:text-slate-400">Total Alerts</div>
          <div className="mt-1 font-mono text-xl font-bold">{summary.total}</div>
        </div>
        <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/8 p-3.5">
          <div className="text-[11px] text-emerald-700 dark:text-emerald-300">Good Votes</div>
          <div className="mt-1 font-mono text-xl font-bold text-emerald-700 dark:text-emerald-300">
            {summary.thumbs_up}
          </div>
        </div>
        <div className="rounded-xl border border-rose-500/25 bg-rose-500/8 p-3.5">
          <div className="text-[11px] text-rose-700 dark:text-rose-300">Bad Votes</div>
          <div className="mt-1 font-mono text-xl font-bold text-rose-700 dark:text-rose-300">
            {summary.thumbs_down}
          </div>
        </div>
        <div className="rounded-xl border border-indigo-500/25 bg-indigo-500/8 p-3.5">
          <div className="text-[11px] text-indigo-700 dark:text-indigo-300">ML Labeled Rows</div>
          <div className="mt-1 font-mono text-xl font-bold text-indigo-700 dark:text-indigo-300">
            {summary.labeled}
          </div>
        </div>
      </div>

      {/* Alert Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-16 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading alert history...
        </div>
      ) : alerts.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-10 text-center dark:border-slate-800">
          <Bell className="mx-auto h-7 w-7 text-slate-400" />
          <p className="mt-2 text-sm font-medium text-slate-700 dark:text-slate-300">
            No alerts match this view yet.
          </p>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Run a watch sweep from the Watchlist tab or wait for scheduled polling to log deals.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {alerts.map((alert) => {
            const verdict = VERDICT_META[alert.verdict];
            const isAuction = alert.alert_type.startsWith("auction");
            return (
              <article
                key={alert.id}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold ${verdict.badgeClass}`}
                      >
                        {verdict.label} · {alert.rule_score.toFixed(0)}/100
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ${
                          isAuction
                            ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                            : "bg-sky-500/15 text-sky-700 dark:text-sky-300"
                        }`}
                      >
                        {isAuction ? (
                          <Gavel className="h-3 w-3" />
                        ) : (
                          <ShoppingBag className="h-3 w-3" />
                        )}
                        {alert.alert_type === "auction_urgent"
                          ? "Urgent Auction"
                          : alert.alert_type === "auction_ending"
                            ? "Ending Auction"
                            : "Buy It Now"}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                        Alert #{alert.id} · Watch #{alert.watch_id} ({alert.watch_query})
                      </span>
                    </div>

                    <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {alert.title}
                    </h2>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
                      <span>{formatTimestamp(alert.created_at)}</span>
                      <span>
                        Median {formatCurrency(alert.median_price)} · Target{" "}
                        {formatCurrency(alert.target_price)}
                      </span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center justify-between gap-4 sm:flex-col sm:items-end">
                    <div className="sm:text-right">
                      <div className="font-mono text-lg font-bold text-slate-900 dark:text-white">
                        {formatCurrency(alert.landed_cost)}
                      </div>
                      <div className="text-xs font-medium text-emerald-600 dark:text-emerald-400">
                        {formatSignedPct(alert.discount_pct)}
                      </div>
                    </div>

                    {alert.ebay_url && (
                      <a
                        href={alert.ebay_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700 dark:bg-emerald-600 dark:hover:bg-emerald-500"
                      >
                        View on eBay
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>

                {/* Feedback & Outcome Controls */}
                <div className="mt-3.5 flex flex-col gap-3 border-t border-slate-100 pt-3 dark:border-slate-800/80 lg:flex-row lg:items-center lg:justify-between">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busyId === alert.id}
                      onClick={() => void handleFeedback(alert.id, "thumbs_up")}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                        alert.feedback === "thumbs_up"
                          ? "border-emerald-500 bg-emerald-500/20 text-emerald-700 dark:text-emerald-200"
                          : "border-slate-300 text-slate-600 hover:border-emerald-500/50 hover:text-emerald-600 dark:border-slate-700 dark:text-slate-300"
                      }`}
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                      Good Deal
                    </button>
                    <button
                      type="button"
                      disabled={busyId === alert.id}
                      onClick={() => void handleFeedback(alert.id, "thumbs_down")}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                        alert.feedback === "thumbs_down"
                          ? "border-rose-500 bg-rose-500/20 text-rose-700 dark:text-rose-200"
                          : "border-slate-300 text-slate-600 hover:border-rose-500/50 hover:text-rose-600 dark:border-slate-700 dark:text-slate-300"
                      }`}
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                      Bad Deal
                    </button>

                    <div className="mx-1 hidden h-4 w-px bg-slate-200 dark:bg-slate-800 sm:block" />

                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-slate-500 dark:text-slate-400">
                        Outcome:
                      </span>
                      {OUTCOMES.map((outcome) => (
                        <button
                          key={outcome}
                          type="button"
                          disabled={busyId === alert.id}
                          onClick={() => void handleOutcome(alert.id, outcome)}
                          className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors ${
                            alert.outcome === outcome
                              ? "border-indigo-500 bg-indigo-500/20 text-indigo-700 dark:text-indigo-200"
                              : "border-slate-200 text-slate-600 hover:border-slate-400 dark:border-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
                          }`}
                        >
                          {alert.outcome === outcome && <CheckCircle2 className="h-3 w-3" />}
                          {OUTCOME_LABELS[outcome]}
                        </button>
                      ))}
                    </div>
                  </div>

                  <input
                    type="text"
                    value={notes[alert.id] ?? ""}
                    onChange={(e) => setNotes((prev) => ({ ...prev, [alert.id]: e.target.value }))}
                    placeholder="Optional note (saved with next click)"
                    aria-label={`Note for alert ${alert.id}`}
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none dark:border-slate-800 dark:bg-slate-950/70 dark:text-slate-200 lg:w-64"
                  />
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
