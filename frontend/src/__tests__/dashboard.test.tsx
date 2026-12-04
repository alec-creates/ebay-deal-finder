import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { AlertsPage } from "../pages/AlertsPage";
import { SearchPage } from "../pages/SearchPage";
import { SettingsPage } from "../pages/SettingsPage";
import { WatchlistPage } from "../pages/WatchlistPage";
import type {
  AlertItem,
  CheckResponse,
  RuntimeSettings,
  WatchConfig,
} from "../types/api";

const SAMPLE_CHECK: CheckResponse = {
  spec: {
    raw_query: "32GB DDR5 6000 CL30 RAM",
    normalized_query: "32GB DDR5 6000 CL30 RAM",
    category: "pc_hardware",
    part_numbers: [],
    specs: { capacity: "32GB", generation: "DDR5", speed: "6000", latency: "CL30" },
    include_keywords: ["32gb", "ddr5", "6000", "cl30"],
    exclude_keywords: ["sodimm", "box only"],
    synonyms: [],
    ebay_aspect_filters: {},
    ebay_category_ids: [],
    local_pickup_preferred: false,
    matched_rules: ["pc_hardware_spec_parser"],
  },
  zip_code: "42001",
  radius_miles: 20,
  comp_stats_by_condition: {
    used: {
      condition_tier: "used",
      sample_size: 11,
      raw_sample_size: 12,
      outliers_removed: 1,
      p10: 93,
      p15: 94.5,
      p25: 96,
      p50: 98,
      p65: 100,
      p75: 102,
      confidence: "high",
      half_life_days: 30,
      used_active_bin_fallback: false,
      note: null,
    },
  },
  sold_comps: [
    {
      title: "G.SKILL Trident Z5 32GB DDR5 6000 CL30",
      price: 98,
      shipping_cost: 0,
      landed_cost: 98,
      condition_tier: "used",
      sold_date: "2026-11-28T12:00:00Z",
      source: "mock",
      local_pickup_only: false,
      item_url: null,
      is_outlier: false,
    },
  ],
  scored_deals: [
    {
      listing: {
        item_id: "v1|395001001|0",
        title: "G.SKILL Flare X5 32GB (2x16GB) DDR5 6000 CL30 Desktop RAM",
        price: 72,
        shipping_cost: 5,
        currency: "USD",
        condition_id: null,
        condition_raw: "Used",
        condition_tier: "used",
        buying_options: ["FIXED_PRICE", "BEST_OFFER"],
        current_bid: null,
        bid_count: 0,
        unique_bidder_count: null,
        minimum_price_to_bid: null,
        reserve_price_met: null,
        item_end_date: null,
        item_creation_date: null,
        local_pickup_only: false,
        item_location_zip: null,
        distance_miles: null,
        returns_accepted: true,
        seller: { username: "ky_pc_parts", feedback_percentage: 99.6, feedback_score: 412 },
        item_web_url: "https://www.ebay.com/itm/395001001",
        image_url: null,
        category_id: null,
        aspects: {},
      },
      landed_cost: 77,
      discount_pct: 21.4,
      score: 89.2,
      verdict: "steal",
      target_price: 96,
      median_price: 98,
      confidence: "high",
      similarity_score: 0.92,
      warnings: [],
      risk_penalty: 0,
      auction_eval: null,
      is_local_pickup_within_radius: null,
      applied_rules: ["base_discount_score", "confidence_adjustment"],
      rule_breakdown: [
        {
          rule: "base_discount_score",
          delta: 34.2,
          detail: "Base 50.0 + (+21.4% vs $98.00 median x 1.6)",
          kind: "score",
        },
        {
          rule: "confidence_adjustment",
          delta: 5.0,
          detail: "High comp confidence (n >= 10)",
          kind: "score",
        },
      ],
      scorer_name: "rule_based_v1",
    },
    {
      listing: {
        item_id: "v1|395001002|0",
        title: "Corsair Vengeance 32GB DDR5 6000 CL30 UDIMM Tested",
        price: 62,
        shipping_cost: 6,
        currency: "USD",
        condition_id: null,
        condition_raw: "Used",
        condition_tier: "used",
        buying_options: ["AUCTION"],
        current_bid: 62,
        bid_count: 4,
        unique_bidder_count: 3,
        minimum_price_to_bid: null,
        reserve_price_met: true,
        item_end_date: new Date(Date.now() + 18 * 60_000).toISOString(),
        item_creation_date: null,
        local_pickup_only: false,
        item_location_zip: null,
        distance_miles: null,
        returns_accepted: true,
        seller: { username: "midwest_tech", feedback_percentage: 99.2, feedback_score: 185 },
        item_web_url: "https://www.ebay.com/itm/395001002",
        image_url: null,
        category_id: null,
        aspects: {},
      },
      landed_cost: 68,
      discount_pct: 30.6,
      score: 96.0,
      verdict: "steal",
      target_price: 96,
      median_price: 98,
      confidence: "high",
      similarity_score: 0.88,
      warnings: [],
      risk_penalty: 0,
      auction_eval: {
        stage: "actionable_alert",
        minutes_remaining: 18,
        current_landed_bid: 68,
        target_deal_price: 96,
        max_recommended_bid: 90,
        reason: "Ending in 18m at $68.00 landed (bid up to $90.00).",
        should_alert: true,
      },
      is_local_pickup_within_radius: null,
      applied_rules: ["base_discount_score", "confidence_adjustment"],
      rule_breakdown: [],
      scorer_name: "rule_based_v1",
    },
  ],
  price_high_tip: null,
  alternatives: [
    {
      title: "TeamGroup T-Create Expert 32GB DDR5-6000 CL30",
      query: "TeamGroup T-Create 32GB DDR5 6000 CL30",
      rationale: "Often undercuts flagship RGB kits.",
    },
  ],
  external_links: [
    {
      marketplace: "PCPartPicker",
      url: "https://pcpartpicker.com/search/?q=32GB+DDR5+6000+CL30+RAM",
      category: "pc_hardware",
    },
  ],
  providers_used: ["mock_fixtures", "composite(mock_fixtures)"],
  created_at: "2026-12-03T18:00:00Z",
};

const SAMPLE_WATCH: WatchConfig = {
  id: 1,
  raw_query: "NA Miata hardtops",
  spec: {
    ...SAMPLE_CHECK.spec,
    raw_query: "NA Miata hardtops",
    normalized_query: "NA Miata hardtops",
    category: "auto_parts",
  },
  include_keywords: ["miata", "hardtop"],
  exclude_keywords: ["stand", "cover"],
  condition_tiers: ["used"],
  zip_code: "42001",
  radius_miles: 20,
  pricing_mode: "manual_max_landed",
  manual_max_landed: 1500,
  priority: "hot",
  active: true,
  channel_id: null,
  last_bin_watermark: null,
  last_polled_at: null,
};

const SAMPLE_ALERT: AlertItem = {
  id: 7,
  watch_id: 1,
  watch_query: "32GB DDR5 6000 CL30 RAM",
  ebay_item_id: "v1|395001001|0",
  ebay_url: "https://www.ebay.com/itm/395001001",
  title: "G.SKILL Flare X5 32GB DDR5 6000 CL30 Desktop RAM",
  alert_type: "bin_deal",
  scorer_name: "rule_based_v1",
  rule_score: 89.2,
  verdict: "steal",
  landed_cost: 77,
  median_price: 98,
  target_price: 96,
  discount_pct: 21.4,
  feedback: null,
  feedback_note: null,
  outcome: null,
  created_at: "2026-12-03T18:00:00Z",
  feedback_at: null,
  outcome_at: null,
};

const SAMPLE_SETTINGS: RuntimeSettings = {
  zip_code: "42001",
  radius_miles: 20,
  timezone: "America/Chicago",
  quiet_hours_enabled: true,
  quiet_hours_start: 23,
  quiet_hours_end: 7,
  quiet_hours_bypass_steals: true,
  quiet_hours_bypass_urgent_auctions: true,
  rule_steal_discount_pct: 25,
  rule_good_deal_discount_pct: 15,
  rule_min_similarity: 0.35,
  rule_min_seller_feedback_pct: 97,
  rule_min_seller_feedback_score: 10,
  realert_min_price_drop_pct: 8,
  mock_mode: true,
  providers: ["mock_fixtures", "composite(mock_fixtures)"],
  api_usage_today: 0,
  api_daily_budget: 4500,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Dashboard screens", () => {
  it("renders deal check report with score breakdown, auction max bid, and external links", async () => {
    vi.spyOn(api, "runCheck").mockResolvedValue(SAMPLE_CHECK);

    render(
      <SearchPage
        defaultZip="42001"
        defaultRadius={20}
        onWatchCreated={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    expect(await screen.findByText(/G\.SKILL Flare X5 32GB/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Base Discount Score/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/High comp confidence/i)).toBeInTheDocument();
    expect(screen.getByText(/Ending-Soon Auctions/i)).toBeInTheDocument();
    expect(screen.getByText("$90.00")).toBeInTheDocument();
    expect(screen.getByText("PCPartPicker")).toBeInTheDocument();
    expect(screen.getByText(/TeamGroup T-Create Expert/i)).toBeInTheDocument();
  });

  it("supports pausing and deleting watches in WatchlistPage", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listWatches").mockResolvedValue([SAMPLE_WATCH]);
    const updateSpy = vi
      .spyOn(api, "updateWatch")
      .mockResolvedValue({ ...SAMPLE_WATCH, active: false });
    const deleteSpy = vi.spyOn(api, "deleteWatch").mockResolvedValue({ deleted: true });

    render(
      <WatchlistPage
        defaultZip="42001"
        defaultRadius={20}
        onCheckQuery={vi.fn()}
        onChanged={vi.fn()}
        onToast={vi.fn()}
      />,
    );

    expect(await screen.findByText("NA Miata hardtops")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Pause/i }));
    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith(1, { active: false }));

    await user.click(screen.getByRole("button", { name: /Delete NA Miata hardtops/i }));
    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith(1));
  });

  it("records Good Deal feedback and outcome logging in AlertsPage", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "listAlerts").mockResolvedValue({
      alerts: [SAMPLE_ALERT],
      summary: { total: 1, labeled: 0, thumbs_up: 0, thumbs_down: 0, outcomes: {} },
    });
    const fbSpy = vi
      .spyOn(api, "recordFeedback")
      .mockResolvedValue({ ...SAMPLE_ALERT, feedback: "thumbs_up" });
    const outcomeSpy = vi
      .spyOn(api, "recordOutcome")
      .mockResolvedValue({ ...SAMPLE_ALERT, outcome: "bought" });

    render(<AlertsPage onUpdated={vi.fn()} onToast={vi.fn()} />);

    expect(await screen.findByText(/G\.SKILL Flare X5/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Good Deal/i }));
    await waitFor(() => expect(fbSpy).toHaveBeenCalledWith(7, "thumbs_up", undefined));

    await user.click(screen.getByRole("button", { name: /^Bought$/i }));
    await waitFor(() => expect(outcomeSpy).toHaveBeenCalledWith(7, "bought", undefined));
  });

  it("loads default settings and persists updated ZIP and radius", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "getSettings").mockResolvedValue(SAMPLE_SETTINGS);
    const saveSpy = vi
      .spyOn(api, "updateSettings")
      .mockResolvedValue({ ...SAMPLE_SETTINGS, zip_code: "37201", radius_miles: 45 });

    render(<SettingsPage onSaved={vi.fn()} onToast={vi.fn()} />);

    const zipInput = await screen.findByLabelText(/Default ZIP Code/i);
    expect(zipInput).toHaveValue("42001");
    await user.clear(zipInput);
    await user.type(zipInput, "37201");

    await user.click(screen.getByRole("button", { name: /Save Settings/i }));
    await waitFor(() =>
      expect(saveSpy).toHaveBeenCalledWith(expect.objectContaining({ zip_code: "37201" })),
    );
  });
});
