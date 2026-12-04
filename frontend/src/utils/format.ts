import type {
  AlertOutcome,
  AuctionStage,
  Category,
  ConditionTier,
  ConfidenceLevel,
  DealVerdict,
  WatchPriority,
} from "../types/api";

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: value >= 1000 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatSignedPct(value: number): string {
  if (value > 0) return `-${value.toFixed(1)}% below median`;
  if (value < 0) return `+${Math.abs(value).toFixed(1)}% above median`;
  return "At median";
}

export function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
  }).format(date);
}

export function formatTimestamp(iso: string | null): string {
  if (!iso) return "Never";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

export function formatCountdown(endIso: string | null, nowMs: number): string {
  if (!endIso) return "No end time";
  const diffSec = Math.floor((new Date(endIso).getTime() - nowMs) / 1000);
  if (diffSec <= 0) return "Ended";
  const days = Math.floor(diffSec / 86400);
  const hours = Math.floor((diffSec % 86400) / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  const secs = diffSec % 60;
  if (days > 0) return `${days}d ${hours}h ${mins}m`;
  if (hours > 0) return `${hours}h ${mins}m ${secs.toString().padStart(2, "0")}s`;
  return `${mins}m ${secs.toString().padStart(2, "0")}s`;
}

export const CATEGORY_LABELS: Record<Category, string> = {
  pc_hardware: "PC Hardware",
  auto_parts: "Auto Parts",
  apparel: "Apparel",
  general: "General",
};

export const CONDITION_LABELS: Record<ConditionTier, string> = {
  new: "New",
  open_box_refurb: "Open Box / Refurb",
  used: "Used",
  for_parts: "For Parts",
};

export const VERDICT_META: Record<
  DealVerdict,
  { label: string; badgeClass: string; barClass: string }
> = {
  steal: {
    label: "STEAL",
    badgeClass:
      "bg-emerald-500/15 text-emerald-700 border-emerald-500/30 dark:bg-emerald-500/20 dark:text-emerald-300 dark:border-emerald-500/40",
    barClass: "bg-emerald-500",
  },
  good_deal: {
    label: "GOOD DEAL",
    badgeClass:
      "bg-teal-500/15 text-teal-700 border-teal-500/30 dark:bg-teal-500/20 dark:text-teal-300 dark:border-teal-500/40",
    barClass: "bg-teal-500",
  },
  fair: {
    label: "FAIR",
    badgeClass:
      "bg-sky-500/15 text-sky-700 border-sky-500/30 dark:bg-sky-500/20 dark:text-sky-300 dark:border-sky-500/40",
    barClass: "bg-sky-500",
  },
  high: {
    label: "HIGH",
    badgeClass:
      "bg-rose-500/15 text-rose-700 border-rose-500/30 dark:bg-rose-500/20 dark:text-rose-300 dark:border-rose-500/40",
    barClass: "bg-rose-500",
  },
};

export const CONFIDENCE_META: Record<ConfidenceLevel, { label: string; badgeClass: string }> = {
  high: {
    label: "High Conf",
    badgeClass:
      "bg-emerald-500/10 text-emerald-700 border-emerald-500/25 dark:text-emerald-300",
  },
  medium: {
    label: "Med Conf",
    badgeClass: "bg-amber-500/10 text-amber-700 border-amber-500/25 dark:text-amber-300",
  },
  low: {
    label: "Low Conf",
    badgeClass: "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-300",
  },
};

export const PRIORITY_META: Record<WatchPriority, { label: string; cadence: string; cls: string }> =
  {
    hot: {
      label: "Hot",
      cadence: "10m sweep",
      cls: "bg-rose-500/15 text-rose-700 border-rose-500/30 dark:text-rose-300",
    },
    normal: {
      label: "Normal",
      cadence: "30m sweep",
      cls: "bg-indigo-500/15 text-indigo-700 border-indigo-500/30 dark:text-indigo-300",
    },
    relaxed: {
      label: "Relaxed",
      cadence: "2h sweep",
      cls: "bg-slate-500/15 text-slate-700 border-slate-500/30 dark:text-slate-300",
    },
  };

export const AUCTION_STAGE_META: Record<AuctionStage, { label: string; cls: string }> = {
  urgent_alert: {
    label: "Final Warning (<10m)",
    cls: "bg-rose-500/20 text-rose-700 border-rose-500/40 dark:text-rose-300",
  },
  actionable_alert: {
    label: "Closing Soon (10-30m)",
    cls: "bg-amber-500/20 text-amber-700 border-amber-500/40 dark:text-amber-300",
  },
  fast_poll: {
    label: "Fast-Poll Queue",
    cls: "bg-sky-500/15 text-sky-700 border-sky-500/30 dark:text-sky-300",
  },
  track: {
    label: "Tracking",
    cls: "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-300",
  },
  ignore: {
    label: "Watch Only",
    cls: "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-400",
  },
};

export const OUTCOME_LABELS: Record<AlertOutcome, string> = {
  bought: "Bought",
  passed: "Passed",
  missed: "Missed",
  bad_match: "Bad Match",
};

export function formatRuleName(rule: string): string {
  return rule
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}
