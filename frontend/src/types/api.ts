export type Category = "auto_parts" | "apparel" | "pc_hardware" | "general";

export type ConditionTier = "new" | "open_box_refurb" | "used" | "for_parts";

export type BuyingOption = "FIXED_PRICE" | "AUCTION" | "BEST_OFFER";

export type DealVerdict = "steal" | "good_deal" | "fair" | "high";

export type ConfidenceLevel = "high" | "medium" | "low";

export type WatchPriority = "hot" | "normal" | "relaxed";

export type PricingMode = "auto_percentile" | "manual_max_landed";

export type AuctionStage =
  | "ignore"
  | "track"
  | "fast_poll"
  | "actionable_alert"
  | "urgent_alert";

export type FeedbackVote = "thumbs_up" | "thumbs_down";

export type AlertOutcome = "bought" | "passed" | "missed" | "bad_match";

export interface HealthResponse {
  status: string;
  version: string;
  mock_mode: boolean;
  alert_only: boolean;
  providers: string[];
  zip_code: string;
  radius_miles: number;
  active_watches: number;
  total_watches: number;
  total_alerts: number;
  labeled_alerts: number;
  api_usage_today: number;
  api_daily_budget: number;
}

export interface SearchSpec {
  raw_query: string;
  normalized_query: string;
  category: Category;
  part_numbers: string[];
  specs: Record<string, string>;
  include_keywords: string[];
  exclude_keywords: string[];
  synonyms: string[];
  ebay_aspect_filters: Record<string, string[]>;
  ebay_category_ids: string[];
  local_pickup_preferred: boolean;
  matched_rules: string[];
}

export interface SellerInfo {
  username: string;
  feedback_percentage: number;
  feedback_score: number;
}

export interface Listing {
  item_id: string;
  title: string;
  price: number;
  shipping_cost: number;
  currency: string;
  condition_id: string | null;
  condition_raw: string;
  condition_tier: ConditionTier;
  buying_options: BuyingOption[];
  current_bid: number | null;
  bid_count: number;
  unique_bidder_count: number | null;
  minimum_price_to_bid: number | null;
  reserve_price_met: boolean | null;
  item_end_date: string | null;
  item_creation_date: string | null;
  local_pickup_only: boolean;
  item_location_zip: string | null;
  distance_miles: number | null;
  returns_accepted: boolean;
  seller: SellerInfo;
  item_web_url: string;
  image_url: string | null;
  category_id: string | null;
  aspects: Record<string, string>;
}

export interface CompStats {
  condition_tier: ConditionTier;
  sample_size: number;
  raw_sample_size: number;
  outliers_removed: number;
  p10: number;
  p15: number;
  p25: number;
  p50: number;
  p65: number;
  p75: number;
  confidence: ConfidenceLevel;
  half_life_days: number;
  used_active_bin_fallback: boolean;
  note: string | null;
}

export interface SoldCompPoint {
  title: string;
  price: number;
  shipping_cost: number;
  landed_cost: number;
  condition_tier: ConditionTier;
  sold_date: string;
  source: string;
  local_pickup_only: boolean;
  item_url: string | null;
  is_outlier: boolean;
}

export interface AuctionEvaluation {
  stage: AuctionStage;
  minutes_remaining: number;
  current_landed_bid: number;
  target_deal_price: number;
  max_recommended_bid: number;
  reason: string;
  should_alert: boolean;
}

export interface RuleContribution {
  rule: string;
  delta: number;
  detail: string;
  kind: "score" | "penalty" | "info";
}

export interface ScoredDeal {
  listing: Listing;
  landed_cost: number;
  discount_pct: number;
  score: number;
  verdict: DealVerdict;
  target_price: number;
  median_price: number;
  confidence: ConfidenceLevel;
  similarity_score: number;
  warnings: string[];
  risk_penalty: number;
  auction_eval: AuctionEvaluation | null;
  is_local_pickup_within_radius: boolean | null;
  applied_rules: string[];
  rule_breakdown: RuleContribution[];
  scorer_name: string;
}

export interface BestOfferCandidate {
  title: string;
  ask: number;
  shipping: number;
  suggested_offer: number;
  url: string;
}

export interface PriceHighTip {
  active_floor: number;
  comp_median: number;
  premium_pct: number;
  sample_size: number;
  summary: string;
  recommendations: string[];
  best_offer_candidates: BestOfferCandidate[];
}

export interface AlternativeSuggestion {
  title: string;
  query: string;
  rationale: string;
}

export interface ExternalLink {
  marketplace: string;
  url: string;
  category: Category;
}

export interface CheckRequest {
  query: string;
  zip_code?: string;
  radius_miles?: number;
  manual_max_landed?: number;
  allowed_conditions?: ConditionTier[];
  extra_excludes?: string[];
}

export interface CheckResponse {
  spec: SearchSpec;
  zip_code: string;
  radius_miles: number;
  comp_stats_by_condition: Partial<Record<ConditionTier, CompStats>>;
  sold_comps: SoldCompPoint[];
  scored_deals: ScoredDeal[];
  price_high_tip: PriceHighTip | null;
  alternatives: AlternativeSuggestion[];
  external_links: ExternalLink[];
  providers_used: string[];
  created_at: string;
}

export interface WatchConfig {
  id: number;
  raw_query: string;
  spec: SearchSpec;
  include_keywords: string[];
  exclude_keywords: string[];
  condition_tiers: ConditionTier[];
  zip_code: string;
  radius_miles: number;
  pricing_mode: PricingMode;
  manual_max_landed: number | null;
  priority: WatchPriority;
  active: boolean;
  channel_id: number | null;
  last_bin_watermark: string | null;
  last_polled_at: string | null;
}

export interface WatchCreateRequest {
  raw_query: string;
  priority: WatchPriority;
  manual_max_landed?: number | null;
  condition_tiers?: ConditionTier[];
  exclude_keywords?: string[];
  zip_code?: string;
  radius_miles?: number;
}

export interface WatchUpdateRequest {
  priority?: WatchPriority;
  manual_max_landed?: number | null;
  clear_manual_max?: boolean;
  condition_tiers?: ConditionTier[];
  exclude_keywords?: string[];
  zip_code?: string;
  radius_miles?: number;
  active?: boolean;
}

export interface WatchPollResponse {
  watch_id: number;
  bin_alerts: number;
  auction_alerts: number;
  total_emitted: number;
}

export interface AlertItem {
  id: number;
  watch_id: number;
  watch_query: string;
  ebay_item_id: string;
  ebay_url: string | null;
  title: string;
  alert_type: string;
  scorer_name: string;
  rule_score: number;
  verdict: DealVerdict;
  landed_cost: number;
  median_price: number;
  target_price: number;
  discount_pct: number;
  feedback: FeedbackVote | null;
  feedback_note: string | null;
  outcome: AlertOutcome | null;
  created_at: string;
  feedback_at: string | null;
  outcome_at: string | null;
}

export interface AlertsSummary {
  total: number;
  labeled: number;
  thumbs_up: number;
  thumbs_down: number;
  outcomes: Record<string, number>;
}

export interface AlertsListResponse {
  alerts: AlertItem[];
  summary: AlertsSummary;
}

export interface RuntimeSettings {
  zip_code: string;
  radius_miles: number;
  timezone: string;
  quiet_hours_enabled: boolean;
  quiet_hours_start: number;
  quiet_hours_end: number;
  quiet_hours_bypass_steals: boolean;
  quiet_hours_bypass_urgent_auctions: boolean;
  rule_steal_discount_pct: number;
  rule_good_deal_discount_pct: number;
  rule_min_similarity: number;
  rule_min_seller_feedback_pct: number;
  rule_min_seller_feedback_score: number;
  realert_min_price_drop_pct: number;
  mock_mode: boolean;
  providers: string[];
  api_usage_today: number;
  api_daily_budget: number;
}

export type RuntimeSettingsUpdate = Partial<
  Omit<RuntimeSettings, "mock_mode" | "providers" | "api_usage_today" | "api_daily_budget">
>;

export interface ImportCompsRequest {
  query: string;
  mode: "prices" | "csv" | "json";
  prices_text?: string;
  condition_tier?: ConditionTier;
  csv_text?: string;
  json_text?: string;
}

export interface ImportCompsResponse {
  query_key: string;
  normalized_query: string;
  imported_count: number;
  comp_stats_by_condition: Partial<Record<ConditionTier, CompStats>>;
}

export interface StoredCompItem {
  query_key: string;
  title: string;
  price: number;
  shipping_cost: number;
  landed_cost: number;
  condition_tier: ConditionTier;
  sold_date: string;
  source: string;
  local_pickup_only: boolean;
  item_url: string | null;
}

export interface StoredCompsResponse {
  comps: StoredCompItem[];
  queries: { query_key: string; count: number }[];
}
