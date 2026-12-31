export type ProvenanceBadge = "MODEL" | "DATA" | "MANAGER" | "SIMULATED";
export type GoalMode = "reach" | "safer" | "engagement";

export interface BriefRules {
  max_share_per_creator: number;
  max_posts: number;
  second_post_multiplier: number;
}

export interface CampaignBrief {
  sentence?: string;
  product: string;
  audience: string;
  budget_inr: number;
  budget_assumed?: boolean;
  matched_budget_text?: string | null;
  goal: GoalMode;
  topics: string[];
  avoid: string[];
  go_live: string;
  price_model: "followers" | "views" | "mixed";
  price_overrides: Record<string, number>;
  rules: BriefRules;
  forced_in: string[];
  forced_out: string[];
  assumed: string[];
}

export interface LedgerEntry {
  id: string;
  key: string;
  label: string;
  value: number;
  formatted: string;
  badge: ProvenanceBadge;
  source: string;
}

export interface TopFactor {
  feature: string;
  label: string;
  contribution: number;
  direction: "up" | "down";
}

export interface ReasoningAspects {
  niche_and_format: string;
  audience_and_usual: string;
  momentum_and_growth: string;
  engagement: string;
  consistency_and_confidence: string;
  value_and_cost: string;
  trust_and_safety: string;
}

export interface PlanItem {
  creator_code: string;
  posts: number;
  unit_price_inr: number;
  spend_inr: number;
  recent_median_views: number;
  usual_views?: number;
  expected_views: number;
  p10_views: number;
  p25_views: number;
  p50_views: number;
  p90_views: number;
  followers: number;
  engagement_rate: number;
  views_per_1k_inr?: number;
  topic?: string;
  topic_raw?: string;
  format?: string;
  tier?: string;
  last_upload_date?: string;
  growth_4w?: number | null;
  momentum?: number | null;
  spread?: number | null;
  posts_30d?: number | null;
  n_hist?: number;
  confidence_label?: string;
  audit_status?: string;
  is_rising_standout?: boolean;
  reasoning_aspects?: ReasoningAspects;
  reasoning_story?: string;
  price_label: ProvenanceBadge;
  views_label: ProvenanceBadge;
  top_factors: TopFactor[];
  arbitration_action: string;
  arbitration_reason: string;
}

export interface SkippedCreator {
  creator_code: string;
  unit_price_inr: number;
  recent_median_views: number;
  p50_views?: number;
  followers?: number;
  topic?: string;
  format?: string;
  tier?: string;
  views_per_1k_inr?: number;
  affordable?: boolean;
  highlight_tag?: string;
  reason: string;
  price_label: ProvenanceBadge;
}

export interface WhyNotPayload {
  creator_code: string;
  feasible: boolean;
  value_lost?: number;
  spend_delta_inr?: number;
  allocation_diff?: Record<string, { before: number; after: number }>;
  forced_allocation?: Record<string, number>;
  loss_ledger_id?: string;
  reason?: string;
}

export interface PlanPayload {
  total_spend_inr: number;
  remaining_budget_inr: number;
  total_expected_views: number;
  total_posts: number;
  items: PlanItem[];
  skipped_creators: SkippedCreator[];
  closest_alternatives?: SkippedCreator[];
  method: string;
  model_version: string;
  is_test_fixture: boolean;
  fixture_notice: string;
  why_not?: WhyNotPayload | null;
}

export interface PlanRange {
  p10: number;
  p50: number;
  p90: number;
  mean: number;
  rho: number;
  n_draws: number;
  plain_label: string;
}

export interface AuditFlag {
  creator_code: string;
  signal: string;
  severity: "hard_rule" | "unusual_numbers";
  message: string;
  badge: ProvenanceBadge;
}

export interface GoalQuestion {
  prompt: string;
  options: { value: GoalMode; label: string }[];
  engagement_loss_ratio: number;
  reach_loss_ratio: number;
  threshold_ratio: number;
  policy_note: string;
}

export interface InfeasibleInfo {
  reason: string;
  conflicting_rule: string;
  suggestion: string;
}

export interface PlanDiffCreator {
  creator_code: string;
  before_posts: number;
  after_posts: number;
}

export interface PlanDiff {
  changed: boolean;
  creators: PlanDiffCreator[];
  spend_delta_inr: number;
  expected_views_delta?: number;
}

export interface PlanResponse {
  intent?: "chat" | "plan";
  brief: CampaignBrief | null;
  understood_summary?: string;
  infeasible: InfeasibleInfo | null;
  plan: PlanPayload | null;
  range: PlanRange | null;
  flags: AuditFlag[];
  selected_flags?: AuditFlag[];
  pool_flagged_count?: number;
  ledger: Record<string, LedgerEntry>;
  question: GoalQuestion | null;
  price_of_caution: {
    value: number;
    formatted: string;
    ledger_id: string;
    is_nonzero?: boolean;
  } | null;
  explanation: string;
  chat_reply?: string;
  firewall_ok: boolean;
  used_fallback: boolean;
}

export interface ScenarioSnapshot {
  id: string;
  label: string;
  sublabel: string;
  budget_inr: number;
  p50_views: number;
  creator_count: number;
  data: PlanResponse;
}

export interface ChatResponse extends PlanResponse {
  action: string;
  new_brief: CampaignBrief;
  diff: PlanDiff;
  approval?: ApprovalRecord | null;
}

export interface ApprovalRecord {
  approval_id: string;
  plan_hash: string;
  model_version: string;
  approved_at: string;
  is_test_fixture: boolean;
  storage_note: string;
  brief: CampaignBrief;
  plan: PlanPayload;
}

export interface FastForwardRow {
  creator_code: string;
  topic?: string;
  planned_posts: number;
  observed_posts: number;
  forecast_views: number;
  actual_views: number;
  miss: boolean;
}

export interface FastForwardResponse {
  disclaimer: string;
  is_test_fixture: boolean;
  artifact_version: string;
  note?: string;
  total_forecast_views: number;
  total_actual_views: number | null;
  rows: FastForwardRow[];
}

export interface StabilityRow {
  creator_code: string;
  selected_worlds: number;
  total_worlds: number;
  selection_share: number;
  summary: string;
}

export interface FlipPointRow {
  creator_code: string;
  forced_in: boolean;
  price_flip_inr: number | null;
  price_headroom_pct: number | null;
  forecast_flip_views: number | null;
  forecast_cushion_pct: number | null;
  summary: string;
}

export interface TripwireRow {
  creator_code: string;
  posts: number;
  low_threshold_views: number;
  action: string;
  rule: string;
}

export interface StandoutResponse {
  stability: {
    n_worlds: number;
    price_models: string[];
    price_label: ProvenanceBadge;
    creators: StabilityRow[];
  } | null;
  flip_points: FlipPointRow[];
  tripwires: TripwireRow[];
}

export interface LeakReportResponse {
  dataset: string;
  status?: string;
  all_automated_checks_passed: boolean | null;
  checks?: Record<string, boolean>;
  n_feature_rows?: number;
  note?: string;
  known_unfixable_leaks: { id: string; severity?: string; summary: string }[];
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  action?: string;
  diff?: PlanDiff | null;
}
