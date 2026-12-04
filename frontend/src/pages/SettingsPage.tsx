import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Loader2, MapPin, MoonStar, Save, Sliders } from "lucide-react";
import { api } from "../api/client";
import type { RuntimeSettings } from "../types/api";

const COMMON_TIMEZONES = [
  "America/Chicago",
  "America/New_York",
  "America/Denver",
  "America/Los_Angeles",
  "UTC",
];

interface SettingsPageProps {
  onSaved: () => void;
  onToast: (message: string, kind?: "success" | "error") => void;
}

export function SettingsPage({ onSaved, onToast }: SettingsPageProps) {
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getSettings();
      setSettings(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to load settings.", "error");
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await api.updateSettings({
        zip_code: settings.zip_code,
        radius_miles: settings.radius_miles,
        timezone: settings.timezone,
        quiet_hours_enabled: settings.quiet_hours_enabled,
        quiet_hours_start: settings.quiet_hours_start,
        quiet_hours_end: settings.quiet_hours_end,
        quiet_hours_bypass_steals: settings.quiet_hours_bypass_steals,
        quiet_hours_bypass_urgent_auctions: settings.quiet_hours_bypass_urgent_auctions,
        rule_steal_discount_pct: settings.rule_steal_discount_pct,
        rule_good_deal_discount_pct: settings.rule_good_deal_discount_pct,
        rule_min_similarity: settings.rule_min_similarity,
        rule_min_seller_feedback_pct: settings.rule_min_seller_feedback_pct,
        rule_min_seller_feedback_score: settings.rule_min_seller_feedback_score,
        realert_min_price_drop_pct: settings.realert_min_price_drop_pct,
      });
      setSettings(updated);
      onSaved();
      onToast("Settings saved and persisted to SQLite.");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save settings.", "error");
    } finally {
      setSaving(false);
    }
  };

  if (loading || !settings) {
    return (
      <div className="flex items-center justify-center py-16 text-sm text-slate-500">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
        Loading settings...
      </div>
    );
  }

  const budgetPct = Math.min(
    100,
    Math.round((settings.api_usage_today / Math.max(1, settings.api_daily_budget)) * 100),
  );

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">
            Settings &amp; Rules Thresholds
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Adjust location defaults, quiet hours, and deterministic scoring thresholds. Changes
            apply immediately and persist in SQLite.
          </p>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-1.5 self-start rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-emerald-600/20 hover:bg-emerald-500 disabled:opacity-50"
        >
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Save Settings
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Location Card */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
          <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
            <MapPin className="h-4 w-4 text-emerald-500" />
            Location &amp; Local Pickup
          </h2>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Used for landed shipping estimates and local-pickup distance filtering (defaults: ZIP
            42001, 20 mi).
          </p>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Default ZIP Code
              </span>
              <input
                type="text"
                required
                pattern="\d{5}(-\d{4})?"
                value={settings.zip_code}
                onChange={(e) => setSettings({ ...settings, zip_code: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Pickup Radius (miles)
              </span>
              <input
                type="number"
                required
                min={1}
                max={500}
                value={settings.radius_miles}
                onChange={(e) =>
                  setSettings({ ...settings, radius_miles: Number(e.target.value) || 20 })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
          </div>
        </section>

        {/* Quiet Hours Card */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
              <MoonStar className="h-4 w-4 text-indigo-500" />
              Quiet Hours
            </h2>
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium">
              <input
                type="checkbox"
                checked={settings.quiet_hours_enabled}
                onChange={(e) =>
                  setSettings({ ...settings, quiet_hours_enabled: e.target.checked })
                }
                className="h-4 w-4 rounded accent-emerald-600"
              />
              Enabled
            </label>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">Timezone</span>
              <select
                value={settings.timezone}
                onChange={(e) => setSettings({ ...settings, timezone: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-2 text-xs dark:border-slate-700 dark:bg-slate-950"
              >
                {COMMON_TIMEZONES.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">Start Hour</span>
              <input
                type="number"
                min={0}
                max={23}
                value={settings.quiet_hours_start}
                onChange={(e) =>
                  setSettings({ ...settings, quiet_hours_start: Number(e.target.value) })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">End Hour</span>
              <input
                type="number"
                min={0}
                max={23}
                value={settings.quiet_hours_end}
                onChange={(e) =>
                  setSettings({ ...settings, quiet_hours_end: Number(e.target.value) })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
          </div>

          <div className="mt-4 flex flex-col gap-2 text-xs text-slate-600 dark:text-slate-300">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={settings.quiet_hours_bypass_steals}
                onChange={(e) =>
                  setSettings({ ...settings, quiet_hours_bypass_steals: e.target.checked })
                }
                className="rounded accent-emerald-600"
              />
              Allow STEAL alerts to bypass quiet hours
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={settings.quiet_hours_bypass_urgent_auctions}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    quiet_hours_bypass_urgent_auctions: e.target.checked,
                  })
                }
                className="rounded accent-emerald-600"
              />
              Allow final-10m urgent auctions to bypass quiet hours
            </label>
          </div>
        </section>

        {/* Rules Engine Thresholds */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
            <Sliders className="h-4 w-4 text-sky-500" />
            Rules Engine Thresholds
          </h2>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Configure discount cutoffs, comp matching strictness, seller trust floors, and
            price-drop re-alert sensitivity.
          </p>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Steal Discount (% below median)
              </span>
              <input
                type="number"
                min={1}
                max={95}
                step="0.5"
                value={settings.rule_steal_discount_pct}
                onChange={(e) =>
                  setSettings({ ...settings, rule_steal_discount_pct: Number(e.target.value) })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Good Deal Discount (% below median)
              </span>
              <input
                type="number"
                min={1}
                max={95}
                step="0.5"
                value={settings.rule_good_deal_discount_pct}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    rule_good_deal_discount_pct: Number(e.target.value),
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Re-alert Price Drop Threshold (%)
              </span>
              <input
                type="number"
                min={1}
                max={90}
                step="0.5"
                value={settings.realert_min_price_drop_pct}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    realert_min_price_drop_pct: Number(e.target.value),
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Min Title Similarity (0.0 – 1.0)
              </span>
              <input
                type="number"
                min={0}
                max={1}
                step="0.05"
                value={settings.rule_min_similarity}
                onChange={(e) =>
                  setSettings({ ...settings, rule_min_similarity: Number(e.target.value) })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Min Seller Feedback (%)
              </span>
              <input
                type="number"
                min={0}
                max={100}
                step="0.5"
                value={settings.rule_min_seller_feedback_pct}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    rule_min_seller_feedback_pct: Number(e.target.value),
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-700 dark:text-slate-300">
                Min Seller Feedback Count
              </span>
              <input
                type="number"
                min={0}
                value={settings.rule_min_seller_feedback_score}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    rule_min_seller_feedback_score: Number(e.target.value),
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </label>
          </div>
        </section>

        {/* Runtime Status & Quota */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800/90 dark:bg-[#0f172a]/90 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div>
              <span className="font-semibold text-slate-900 dark:text-white">
                Active Providers:{" "}
              </span>
              <span className="font-mono text-slate-600 dark:text-slate-300">
                {settings.providers.join(" · ")}
              </span>
            </div>
            <div className="font-mono text-slate-600 dark:text-slate-300">
              Browse API calls today: {settings.api_usage_today} / {settings.api_daily_budget} (
              {budgetPct}%)
            </div>
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
            <div
              className="h-full rounded-full bg-emerald-500 transition-all"
              style={{ width: `${Math.max(2, budgetPct)}%` }}
            />
          </div>
        </section>
      </div>
    </form>
  );
}
