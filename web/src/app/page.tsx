"use client";

import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import type {
  ApprovalRecord,
  CampaignBrief,
  ChatResponse,
  ConversationMessage,
  FastForwardResponse,
  GoalMode,
  LeakReportResponse,
  LedgerEntry,
  PlanItem,
  PlanResponse,
  ProvenanceBadge,
  StandoutResponse,
} from "@/lib/types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

const STARTER_PROMPTS = [
  "Product for students with ₹3 lakh budget",
  "We are launching a sunscreen for college students and have ₹10 lakh",
  "Plan a ₹6 lakh skincare launch — play safer",
];

const QUICK_QUESTIONS = [
  "Why not the biggest creator?",
  "Are these creators safe?",
  "Where does the money go?",
  "What is their niche?",
];

const AVATAR_COLORS = [
  "#7c3aed",
  "#4f46e5",
  "#9333ea",
  "#2563eb",
  "#c026d3",
  "#6d28d9",
];

function formatInr(value: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatCompact(value: number): string {
  return new Intl.NumberFormat("en-IN", {
    notation: "compact",
    maximumFractionDigits: value >= 100_000 ? 1 : 0,
  }).format(value);
}

function avatarColor(code: string): string {
  const num = parseInt(code.replace(/\D/g, ""), 10) || 0;
  return AVATAR_COLORS[num % AVATAR_COLORS.length];
}

function shortFormatPlural(fmt?: string): string {
  if (!fmt || fmt === "Mixed format") return "";
  if (fmt.endsWith("s")) return fmt;
  return `${fmt}s`;
}

function niceScaleMax(maxVal: number): number {
  if (maxVal <= 0) return 100_000;
  const exp = Math.pow(10, Math.floor(Math.log10(maxVal)));
  const scaled = maxVal / exp;
  const nice =
    scaled <= 1.2 ? 1.2 : scaled <= 1.5 ? 1.5 : scaled <= 2 ? 2 : scaled <= 3 ? 3 : scaled <= 5 ? 5 : 10;
  return nice * exp;
}

function buildCardBullets(item: PlanItem): string[] {
  const bullets: string[] = [];
  const hasFormatLift = (item.top_factors || []).some(
    (f) => f.feature === "creator_format_lift" && f.direction === "up",
  );
  if (hasFormatLift && item.format && item.format !== "Mixed format") {
    bullets.push(`${shortFormatPlural(item.format)} beat this creator's usual`);
  } else if (item.momentum !== null && item.momentum !== undefined) {
    if (item.momentum >= 1.15) bullets.push("Views surging right now");
    else if (item.momentum <= 0.85) bullets.push("Recent views have softened");
    else bullets.push("Views holding steady");
  }

  if (
    item.growth_4w !== null &&
    item.growth_4w !== undefined &&
    Math.abs(item.growth_4w * 100) >= 0.5
  ) {
    const pct = item.growth_4w * 100;
    bullets.push(`Audience ${pct >= 0 ? "+" : ""}${pct.toFixed(1)}% in 4 weeks`);
  }

  const paceParts: string[] = [];
  if (item.posts_30d !== null && item.posts_30d !== undefined) {
    paceParts.push(`${item.posts_30d} upload${item.posts_30d === 1 ? "" : "s"} in 30 days`);
  }
  if (item.engagement_rate !== undefined) {
    paceParts.push(`${(item.engagement_rate * 100).toFixed(1)}% like rate`);
  }
  if (paceParts.length > 0) {
    bullets.push(paceParts.join(" · "));
  }

  return bullets.slice(0, 3);
}

function skippedHeadline(reason: string): string {
  const low = reason.toLowerCase();
  if (low.includes("exceeds your entire budget") || low.includes("exceeds total budget")) {
    return "Costs more than your whole budget";
  }
  if (low.includes("40%") || low.includes("cap")) {
    return "Exceeds single-creator spend cap";
  }
  if (low.includes("views/₹1k") || low.includes("marginal")) {
    return "Fewer views for the money";
  }
  return "Lower fit for this brief";
}

function Badge({ kind, onClick }: { kind: ProvenanceBadge; onClick?: () => void }) {
  const cls =
    kind === "SIMULATED"
      ? "badge badge-simulated"
      : kind === "MANAGER"
        ? "badge badge-manager"
        : kind === "MODEL"
          ? "badge badge-model"
          : "badge badge-data";
  return (
    <button type="button" className={cls} onClick={onClick} disabled={!onClick}>
      {kind}
    </button>
  );
}

function storageKeyFor(modelVersion: string): string {
  return `northstar.approvals.v2.${modelVersion}`;
}

export default function HomePage() {
  const [goalInput, setGoalInput] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [data, setData] = useState<PlanResponse | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [expandedReceipts, setExpandedReceipts] = useState<Record<string, boolean>>({});
  const [mobileOpenCode, setMobileOpenCode] = useState<string | null>(null);
  const [mobileTab, setMobileTab] = useState<"plan" | "creators" | "ask">("plan");
  const [approval, setApproval] = useState<ApprovalRecord | null>(null);
  const [fastForward, setFastForward] = useState<FastForwardResponse | null>(null);
  const [standout, setStandout] = useState<StandoutResponse | null>(null);
  const [leakReport, setLeakReport] = useState<LeakReportResponse | null>(null);
  const [activeModal, setActiveModal] = useState<
    null | "receipt" | "fastforward" | "standout" | "leak"
  >(null);
  const [receipt, setReceipt] = useState<LedgerEntry | null>(null);
  const [loading, setLoading] = useState(false);
  const [modalLoading, setModalLoading] = useState(false);
  const [slowNotice, setSlowNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const threadEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setActiveModal(null);
        setReceipt(null);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (messages.length > 0) {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [messages]);

  function openLedgerKey(key: string) {
    if (!data?.ledger) return;
    const entry = Object.values(data.ledger).find((e) => e.key === key);
    if (entry) {
      setReceipt(entry);
      setActiveModal("receipt");
    }
  }

  async function withSlowNotice<T>(fn: () => Promise<T>): Promise<T> {
    setSlowNotice(false);
    const timer = window.setTimeout(() => setSlowNotice(true), 4500);
    try {
      return await fn();
    } finally {
      window.clearTimeout(timer);
      setSlowNotice(false);
    }
  }

  async function submitBrief(sentence: string) {
    const trimmed = sentence.trim();
    if (!trimmed) {
      setError("Describe your product, audience, and budget in a sentence.");
      return;
    }
    setLoading(true);
    setError(null);
    setApproval(null);
    setMessages([]);
    setExpandedReceipts({});
    setFastForward(null);
    setStandout(null);
    setMobileTab("plan");
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/plan`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sentence: trimmed }),
        }),
      );
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `API returned ${res.status}`);
      }
      const next = (await res.json()) as PlanResponse;
      setData(next);
      setGoalInput(trimmed);
      setMobileOpenCode(next.plan?.items?.[0]?.creator_code ?? null);
      if (next.plan?.model_version) {
        try {
          const raw = window.localStorage.getItem(storageKeyFor(next.plan.model_version));
          if (raw) {
            const list = JSON.parse(raw) as ApprovalRecord[];
            const match = list.find(
              (r) =>
                r.brief?.budget_inr === next.brief.budget_inr &&
                r.brief?.sentence === next.brief.sentence,
            );
            if (match) setApproval(match);
          }
        } catch {
          // Ignore storage issues.
        }
      }
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Could not reach the Northstar API";
      setError(
        `${raw.endsWith(".") ? raw : `${raw}.`} Check that FastAPI is running at ${API_BASE}.`,
      );
    } finally {
      setLoading(false);
    }
  }

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!data?.brief || !trimmed) return;
    const userMsg: ConversationMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setChatInput("");
    setMobileTab("ask");
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ brief: data.brief, message: trimmed }),
        }),
      );
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `Request failed (${res.status})`);
      }
      const next = (await res.json()) as ChatResponse;
      setData({ ...next, brief: next.new_brief });
      if (next.plan?.items?.length) {
        setMobileOpenCode(next.plan.items[0].creator_code);
      }
      if (next.approval) saveApproval(next.approval);
      const replyText = next.chat_reply || next.explanation;
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: replyText,
          action: next.action,
          diff: next.diff?.changed ? next.diff : null,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not answer right now.");
    } finally {
      setLoading(false);
    }
  }

  async function chooseGoal(goal: GoalMode) {
    if (!data?.brief) return;
    const nextBrief: CampaignBrief = {
      ...data.brief,
      goal,
      assumed: data.brief.assumed.filter((a) => a !== "goal"),
    };
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/plan`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ brief: nextBrief }),
        }),
      );
      if (!res.ok) throw new Error(`API returned ${res.status}`);
      const next = (await res.json()) as PlanResponse;
      setData(next);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text:
            goal === "engagement"
              ? "Switched plan to prioritise audience response (expected likes)."
              : "Switched plan to prioritise maximum expected reach (views).",
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update goal.");
    } finally {
      setLoading(false);
    }
  }

  function saveApproval(record: ApprovalRecord) {
    setApproval(record);
    try {
      const key = storageKeyFor(record.model_version);
      const raw = window.localStorage.getItem(key);
      const list = raw ? (JSON.parse(raw) as ApprovalRecord[]) : [];
      window.localStorage.setItem(key, JSON.stringify([record, ...list].slice(0, 15)));
    } catch {
      // Ignore storage errors.
    }
  }

  async function handleApprove() {
    if (!data?.plan) return;
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ brief: data.brief, plan: data.plan }),
        }),
      );
      if (!res.ok) throw new Error(`Approval failed (${res.status})`);
      saveApproval((await res.json()) as ApprovalRecord);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setLoading(false);
    }
  }

  function downloadRecord(record: ApprovalRecord) {
    const blob = new Blob([JSON.stringify(record, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${record.approval_id.toLowerCase()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function openFastForward() {
    if (!data?.plan) return;
    setActiveModal("fastforward");
    setModalLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/fastforward`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ plan: data.plan, brief: data.brief }),
      });
      if (!res.ok) throw new Error(`Fast-forward failed (${res.status})`);
      setFastForward((await res.json()) as FastForwardResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fast-forward failed.");
    } finally {
      setModalLoading(false);
    }
  }

  async function openStandout() {
    if (!data?.brief) return;
    setActiveModal("standout");
    setModalLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/standout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: data.brief, n_worlds: 300 }),
      });
      if (!res.ok) throw new Error(`Stress-test failed (${res.status})`);
      setStandout((await res.json()) as StandoutResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stress-test failed.");
    } finally {
      setModalLoading(false);
    }
  }

  async function openLeakAudit() {
    setActiveModal("leak");
    setModalLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/leak-report`);
      if (!res.ok) throw new Error(`Leak report failed (${res.status})`);
      setLeakReport((await res.json()) as LeakReportResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Leak report failed.");
    } finally {
      setModalLoading(false);
    }
  }

  function resetToWelcome() {
    setData(null);
    setMessages([]);
    setApproval(null);
    setError(null);
    setGoalInput("");
    setMobileTab("plan");
  }

  const items = data?.plan?.items ?? [];
  const alternatives = data?.plan?.closest_alternatives ?? [];
  const altCodes = new Set(alternatives.map((a) => a.creator_code));
  const extraSkipped = (data?.plan?.skipped_creators ?? []).filter(
    (s) => !altCodes.has(s.creator_code),
  );
  const sharedScaleMax = useMemo(() => {
    const highs = items.map((i) => {
      const mult = i.posts >= 2 ? 1.8 : 1.0;
      return Math.max(i.p90_views * mult, i.usual_views ?? i.recent_median_views);
    });
    return niceScaleMax(Math.max(100_000, ...highs));
  }, [items]);

  const heroRange = data?.range;
  const heroDotPct =
    heroRange && heroRange.p90 > heroRange.p10
      ? Math.max(
          4,
          Math.min(96, ((heroRange.p50 - heroRange.p10) / (heroRange.p90 - heroRange.p10)) * 100),
        )
      : 50;

  const totalSpend = Math.max(1, data?.plan?.total_spend_inr ?? 1);
  const budgetInr = data?.brief?.budget_inr ?? 0;
  const budgetUsedNote =
    data?.plan && data.plan.remaining_budget_inr < 10_000
      ? "Full budget used"
      : data?.plan
        ? `${formatInr(data.plan.remaining_budget_inr)} left`
        : "";

  const briefTopicLabel = useMemo(() => {
    const topics = data?.brief?.topics ?? [];
    if (!topics.length) return "All niches";
    return topics
      .slice(0, 2)
      .map((t) => t.replace("_", " ").replace(/^\w/, (c) => c.toUpperCase()))
      .join(" · ");
  }, [data?.brief?.topics]);

  const productLabel = useMemo(() => {
    if (!data?.brief) return "";
    const p = data.brief.product.replace(/^\w/, (c) => c.toUpperCase());
    if (data.brief.audience && data.brief.audience !== "general audience") {
      return `${p} for ${data.brief.audience}`;
    }
    return p;
  }, [data?.brief]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <button type="button" className="brand-mark" onClick={resetToWelcome}>
            <span className="brand-icon" aria-hidden="true">
              ✦
            </span>
            <span>NORTHSTAR</span>
          </button>

          {data && (
            <div className="brief-pills">
              <span className="brief-pill">{productLabel}</span>
              <span className="brief-pill">{formatInr(budgetInr)} budget</span>
              <span className="brief-pill">{briefTopicLabel}</span>
              <button type="button" className="new-brief-link" onClick={resetToWelcome}>
                + New brief
              </button>
            </div>
          )}

          <div className="topbar-right">
            <span className="mobile-sim-pill">Prices simulated</span>
            {data?.plan && (
              <button
                type="button"
                className="btn btn-approve desktop-approve-btn"
                onClick={() => void handleApprove()}
                disabled={loading}
              >
                {approval ? "Approved ✓" : "Approve plan"}
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="main">
        <div className="container">
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}

          {slowNotice && (
            <div className="alert alert-info" role="status">
              Computing your plan from real creator history…
            </div>
          )}

          {/* EMPTY WELCOME STATE */}
          {!data ? (
            <section className="welcome-wrap" aria-label="Start a campaign plan">
              <div className="welcome-eyebrow">✦ AI-native creator planning co-pilot</div>
              <h1 className="welcome-title">Turn one sentence into a creator plan you can defend.</h1>
              <p className="welcome-sub">
                Tell us your product, audience, and budget. Northstar checks real creator history,
                explains every pick, and answers any follow-up question.
              </p>

              <form
                className="composer-card"
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  void submitBrief(goalInput);
                }}
              >
                <input
                  className="composer-input"
                  type="text"
                  value={goalInput}
                  onChange={(e) => setGoalInput(e.target.value)}
                  placeholder="e.g. We are launching a sunscreen for college students and have ₹10 lakh"
                  aria-label="Campaign brief"
                />
                <button type="submit" className="btn btn-violet" disabled={loading}>
                  {loading ? "Planning…" : "Build plan"}
                </button>
              </form>

              <div className="starter-row">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-btn"
                    onClick={() => {
                      setGoalInput(prompt);
                      void submitBrief(prompt);
                    }}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <>
              {data.infeasible && (
                <div className="alert alert-error" role="alert">
                  <strong>Could not build a plan:</strong> {data.infeasible.reason}{" "}
                  {data.infeasible.suggestion}
                </div>
              )}

              {approval && (
                <div className="alert alert-success" role="region" aria-label="Saved approval">
                  <div>
                    <strong>Saved approval: {approval.approval_id}</strong>
                    <div className="mono">SHA-256: {approval.plan_hash}</div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => downloadRecord(approval)}
                  >
                    Download JSON
                  </button>
                </div>
              )}

              {data.plan && (
                <div className="workspace-grid">
                  {/* LEFT COLUMN */}
                  <div className="left-col">
                    {/* HERO CARD */}
                    <section
                      className={`hero-card ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}
                      aria-label="Campaign headline"
                    >
                      <div className="hero-top">
                        <div>
                          <div className="hero-eyebrow">
                            <span className="hero-eyebrow-desktop">Your plan is ready · </span>
                            Expected reach
                          </div>
                          <button
                            type="button"
                            className="hero-figure-btn"
                            onClick={() => openLedgerKey("expected_views")}
                            title="Click to inspect source receipt"
                          >
                            <span className="hero-number">
                              {formatCompact(heroRange?.p50 ?? data.plan.total_expected_views)}
                            </span>
                            <span className="hero-unit">views</span>
                          </button>
                        </div>

                        <div className="hero-kpis">
                          <button
                            type="button"
                            className="hero-kpi"
                            onClick={() => openLedgerKey("total_spend")}
                          >
                            <div className="hero-kpi-val">
                              {formatInr(data.plan.total_spend_inr)}
                            </div>
                            <div className="hero-kpi-lbl">{budgetUsedNote}</div>
                          </button>
                          <div className="hero-kpi" style={{ cursor: "default" }}>
                            <div className="hero-kpi-val">{items.length}</div>
                            <div className="hero-kpi-lbl">Creators</div>
                          </div>
                          <button
                            type="button"
                            className="hero-kpi"
                            onClick={() => openLedgerKey("total_posts")}
                          >
                            <div className="hero-kpi-val">{data.plan.total_posts}</div>
                            <div className="hero-kpi-lbl">Posts</div>
                          </button>
                        </div>
                      </div>

                      {heroRange && (
                        <div className="hero-range">
                          <div className="hero-range-title">
                            <strong>8 times in 10</strong>, you will land in this range
                          </div>
                          <div className="hero-range-track">
                            <div
                              className="hero-range-dot"
                              style={{ left: `${heroDotPct}%` }}
                              aria-hidden="true"
                            />
                          </div>
                          <div className="hero-range-labels">
                            <span>Low {formatCompact(heroRange.p10)}</span>
                            <span>
                              <span className="mobile-only-inline">8 times in 10</span>
                              <span className="desktop-only-inline">
                                Middle {formatCompact(heroRange.p50)}
                              </span>
                            </span>
                            <span>High {formatCompact(heroRange.p90)}</span>
                          </div>
                        </div>
                      )}

                      <div className="hero-chips">
                        <button
                          type="button"
                          className="hero-chip"
                          onClick={() => openLedgerKey("expected_views")}
                        >
                          Reach: model estimate
                        </button>
                        <button
                          type="button"
                          className="hero-chip"
                          onClick={() => openLedgerKey("total_spend")}
                        >
                          Prices: simulated
                        </button>
                        {data.price_of_caution?.is_nonzero && (
                          <button
                            type="button"
                            className="hero-chip"
                            onClick={() => openLedgerKey("price_of_caution")}
                          >
                            Safety rules cost {data.price_of_caution.formatted} expected views
                          </button>
                        )}
                      </div>
                    </section>

                    {/* MOBILE KPI ROW */}
                    <div className={`mobile-kpi-row ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}>
                      <button
                        type="button"
                        className="mobile-kpi-card"
                        onClick={() => openLedgerKey("total_spend")}
                      >
                        <div className="mobile-kpi-val">
                          {formatInr(data.plan.total_spend_inr)}
                        </div>
                        <div className="mobile-kpi-lbl">Spend</div>
                      </button>
                      <div className="mobile-kpi-card" style={{ cursor: "default" }}>
                        <div className="mobile-kpi-val">{items.length}</div>
                        <div className="mobile-kpi-lbl">Creators</div>
                      </div>
                      <button
                        type="button"
                        className="mobile-kpi-card"
                        onClick={() => openLedgerKey("total_posts")}
                      >
                        <div className="mobile-kpi-val">{data.plan.total_posts}</div>
                        <div className="mobile-kpi-lbl">Posts</div>
                      </button>
                    </div>

                    {/* OPTIONAL GOAL QUESTION (shown only when loss >= 5%) */}
                    {data.question && (
                      <section
                        className={`question-card ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}
                        aria-label="Goal choice"
                      >
                        <div>
                          <h3 className="question-title">What matters more to you?</h3>
                          <p className="question-sub">
                            The two goals back different creators. Picking wrong loses at least 5%.
                          </p>
                        </div>
                        <div className="segmented" role="group" aria-label="Campaign goal">
                          <button
                            type="button"
                            className={`seg-btn ${data.brief.goal !== "engagement" ? "active" : ""}`}
                            onClick={() => void chooseGoal("reach")}
                            disabled={loading}
                          >
                            Reach · views
                          </button>
                          <button
                            type="button"
                            className={`seg-btn ${data.brief.goal === "engagement" ? "active" : ""}`}
                            onClick={() => void chooseGoal("engagement")}
                            disabled={loading}
                          >
                            Engagement · likes
                          </button>
                        </div>
                      </section>
                    )}

                    {/* MOBILE PRICE OF CAUTION & APPROVE */}
                    {data.price_of_caution?.is_nonzero && (
                      <div
                        className={`mobile-caution-banner ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}
                      >
                        <strong>Price of caution:</strong> safety rules trimmed{" "}
                        {data.price_of_caution.formatted} expected views for more trustworthy picks.
                      </div>
                    )}

                    <div
                      className={`mobile-approve-wrap ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}
                    >
                      <button
                        type="button"
                        className="btn btn-approve"
                        onClick={() => void handleApprove()}
                        disabled={loading}
                      >
                        {approval ? "Approved ✓" : "Approve plan"}
                      </button>
                      <div
                        className="footer-actions"
                        style={{ marginTop: 12, justifyContent: "center" }}
                      >
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => void openFastForward()}
                        >
                          Verify later
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => void openStandout()}
                        >
                          How it holds up
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => void openLeakAudit()}
                        >
                          Data &amp; leak audit
                        </button>
                      </div>
                    </div>

                    {/* YOUR CREATORS 2-COLUMN GRID */}
                    <section
                      className={mobileTab !== "creators" ? "mobile-hidden" : ""}
                      aria-label="Recommended creators"
                    >
                      <div className="section-head" style={{ marginBottom: 12 }}>
                        <h2>Your {items.length} creators</h2>
                        <span className="section-caption">
                          {items.filter((i) => i.is_rising_standout).length > 0
                            ? `${items.filter((i) => i.is_rising_standout).length} rising standout${items.filter((i) => i.is_rising_standout).length === 1 ? "" : "s"} won on merit · `
                            : ""}
                          Range bars share one scale, 0 to {formatCompact(sharedScaleMax)} views
                        </span>
                      </div>

                      <div className="creator-grid">
                        {items.map((item) => {
                          const codeDigits = item.creator_code.replace(/\D/g, "");
                          const mult = item.posts >= 2 ? 1.8 : 1.0;
                          const low = item.p10_views * mult;
                          const high = item.p90_views * mult;
                          const leftPct = Math.max(
                            0,
                            Math.min(96, (low / sharedScaleMax) * 100),
                          );
                          const widthPct = Math.max(
                            4,
                            Math.min(100 - leftPct, ((high - low) / sharedScaleMax) * 100),
                          );
                          const dotVal = item.usual_views ?? item.recent_median_views;
                          const dotPct = Math.max(
                            2,
                            Math.min(98, (dotVal / sharedScaleMax) * 100),
                          );
                          const isFlagged = item.audit_status === "Worth checking";
                          const momClass =
                            item.momentum !== null && item.momentum !== undefined
                              ? item.momentum >= 1.0
                                ? "up"
                                : item.momentum < 0.85
                                  ? "down"
                                  : ""
                              : "";
                          const bullets = buildCardBullets(item);
                          const nicheText = [
                            item.tier,
                            item.format && item.format !== "Mixed format"
                              ? shortFormatPlural(item.format)
                              : item.topic,
                          ]
                            .filter(Boolean)
                            .join(" · ");
                          const isReceiptOpen = Boolean(expandedReceipts[item.creator_code]);
                          const isMobileOpen = mobileOpenCode === item.creator_code;

                          return (
                            <article
                              key={item.creator_code}
                              className={`creator-card ${isFlagged ? "flagged" : ""}`}
                            >
                              <button
                                type="button"
                                className="creator-card-head creator-card-toggle"
                                onClick={() =>
                                  setMobileOpenCode(isMobileOpen ? null : item.creator_code)
                                }
                              >
                                <div className="creator-id-group">
                                  <span
                                    className="avatar-tile"
                                    style={{ background: avatarColor(item.creator_code) }}
                                  >
                                    {codeDigits}
                                  </span>
                                  <div style={{ minWidth: 0 }}>
                                    <div className="creator-code-row">
                                      <span className="creator-code">{item.creator_code}</span>
                                      {item.is_rising_standout && (
                                        <span className="rising-pill">↗ Rising</span>
                                      )}
                                      <span
                                        className={`creator-check-inline ${isFlagged ? "warn" : "ok"}`}
                                      >
                                        {isFlagged ? "! Check" : "✓"}
                                      </span>
                                    </div>
                                    <div className="creator-sub">{nicheText}</div>
                                  </div>
                                </div>
                                <div className="creator-price">
                                  <div className="creator-price-val">
                                    {formatInr(item.spend_inr)}
                                  </div>
                                  <div className="creator-posts">
                                    {item.posts} post{item.posts === 1 ? "" : "s"}
                                  </div>
                                </div>
                              </button>

                              <div
                                className={`creator-body ${
                                  mobileTab === "creators" && !isMobileOpen ? "mobile-hidden" : ""
                                }`}
                              >
                                <div className="mini-kpis">
                                  <div className="mini-kpi">
                                    <div className="mini-kpi-val">
                                      {formatCompact(dotVal)}
                                    </div>
                                    <div className="mini-kpi-lbl">Typical post</div>
                                  </div>
                                  <div className="mini-kpi">
                                    <div className={`mini-kpi-val ${momClass}`}>
                                      {item.momentum !== null && item.momentum !== undefined
                                        ? `${item.momentum.toFixed(2)}×`
                                        : "—"}
                                    </div>
                                    <div className="mini-kpi-lbl">Recent vs usual</div>
                                  </div>
                                  <div className="mini-kpi">
                                    <div className="mini-kpi-val">
                                      {Math.round(item.views_per_1k_inr ?? 0).toLocaleString(
                                        "en-IN",
                                      )}
                                    </div>
                                    <div className="mini-kpi-lbl">Views per ₹1,000</div>
                                  </div>
                                </div>

                                <div>
                                  <div className="card-range-head">
                                    <span>Likely views, 8 in 10</span>
                                    <strong>
                                      {formatCompact(low)} – {formatCompact(high)}
                                    </strong>
                                  </div>
                                  <div className="card-range-track">
                                    <div
                                      className="card-range-fill"
                                      style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                                    />
                                    <div
                                      className="card-range-dot"
                                      style={{ left: `${dotPct}%` }}
                                      title={`Typical post: ${formatCompact(dotVal)} views`}
                                    />
                                  </div>
                                </div>

                                <ul className="card-bullets">
                                  {bullets.map((b) => (
                                    <li key={b}>{b}</li>
                                  ))}
                                </ul>

                                <div className={`status-banner ${isFlagged ? "warn" : "ok"}`}>
                                  {isFlagged
                                    ? "! Worth checking: unusual recent numbers. Forecast trimmed, held to 1 post"
                                    : `✓ No flags · ${
                                        item.confidence_label
                                          ? item.confidence_label.toLowerCase()
                                          : "moderate swing"
                                      } in post views`}
                                </div>

                                <button
                                  type="button"
                                  className="details-link"
                                  onClick={() =>
                                    setExpandedReceipts((prev) => ({
                                      ...prev,
                                      [item.creator_code]: !isReceiptOpen,
                                    }))
                                  }
                                >
                                  {isReceiptOpen ? "Hide source & story ▴" : "Source & story ▾"}
                                </button>

                                {isReceiptOpen && (
                                  <div className="expanded-receipt">
                                    <div>{item.reasoning_story}</div>
                                    <div className="receipt-chips">
                                      <Badge
                                        kind={item.views_label}
                                        onClick={() => openLedgerKey("expected_views")}
                                      />
                                      <Badge
                                        kind={item.price_label}
                                        onClick={() => openLedgerKey("total_spend")}
                                      />
                                      <span className="muted">
                                        {item.topic} · {item.format} · {item.n_hist ?? 0} prior
                                        posts
                                      </span>
                                    </div>
                                  </div>
                                )}
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </section>

                    {/* WHO WE SKIPPED, AND WHY */}
                    {alternatives.length > 0 && (
                      <section
                        className={`card-surface ${mobileTab !== "plan" ? "mobile-hidden" : ""}`}
                        aria-label="Who we skipped, and why"
                      >
                        <div className="section-head" style={{ marginBottom: 6 }}>
                          <h2>Who we skipped, and why</h2>
                        </div>
                        <div className="skipped-list">
                          {alternatives.map((alt) => (
                            <div key={alt.creator_code} className="skipped-row">
                              <div>
                                <div className="skipped-code">{alt.creator_code}</div>
                                <div className="skipped-tag">
                                  {(alt.highlight_tag || "Alternative")
                                    .replace(" skipped", "")
                                    .replace(" alternative", "")}
                                </div>
                              </div>
                              <div>
                                <div className="skipped-headline">
                                  {skippedHeadline(alt.reason)}
                                </div>
                                <div className="skipped-sub">
                                  {alt.reason.includes(formatInr(alt.unit_price_inr))
                                    ? alt.reason
                                    : `${formatInr(alt.unit_price_inr)} · ${alt.reason}`}
                                </div>
                              </div>
                              <button
                                type="button"
                                className="btn btn-outline-violet btn-sm"
                                onClick={() => void sendMessage(`Why not ${alt.creator_code}?`)}
                                disabled={loading}
                              >
                                Ask why
                              </button>
                            </div>
                          ))}
                        </div>

                        <details className="skipped-more">
                          <summary>
                            {extraSkipped.length} more candidate
                            {extraSkipped.length === 1 ? "" : "s"} considered
                            {(data.pool_flagged_count ?? 0) > 0
                              ? ` · ${data.pool_flagged_count} other candidates flagged “worth checking”`
                              : ""}
                          </summary>
                          <div className="skipped-more-table">
                            {extraSkipped.map((s) => (
                              <div key={s.creator_code} className="skipped-more-row">
                                <span>
                                  <strong>{s.creator_code}</strong> · {formatInr(s.unit_price_inr)}
                                  {s.topic ? ` · ${s.topic}` : ""}
                                </span>
                                <button
                                  type="button"
                                  className="details-link"
                                  onClick={() => void sendMessage(`Why not ${s.creator_code}?`)}
                                >
                                  Ask why
                                </button>
                              </div>
                            ))}
                          </div>
                        </details>
                      </section>
                    )}
                  </div>

                  {/* RIGHT STICKY RAIL */}
                  <aside
                    className={`right-rail ${mobileTab !== "ask" ? "mobile-hidden" : ""}`}
                    aria-label="Ask Northstar and budget split"
                  >
                    <section className="ask-card">
                      <div>
                        <h2 className="ask-title">Ask Northstar</h2>
                        <p className="ask-sub">Answers come from your data and ledger</p>
                      </div>

                      <div className="thread-box" aria-live="polite">
                        {messages.length === 0 ? (
                          <div className="muted" style={{ fontSize: "0.78rem" }}>
                            Ask any question, compare two creators, or say{" "}
                            <em>&ldquo;reduce the budget to ₹2 lakh&rdquo;</em>.
                          </div>
                        ) : (
                          messages.map((m) => (
                            <div
                              key={m.id}
                              className={`bubble ${
                                m.role === "user" ? "bubble-user" : "bubble-assistant"
                              }`}
                            >
                              {m.text}
                              {m.diff?.changed && (
                                <div>
                                  <span className="diff-pill">
                                    Plan updated
                                    {m.diff.spend_delta_inr !== 0
                                      ? ` · ${m.diff.spend_delta_inr > 0 ? "+" : ""}${formatInr(m.diff.spend_delta_inr)}`
                                      : ""}
                                  </span>
                                </div>
                              )}
                            </div>
                          ))
                        )}
                        <div ref={threadEndRef} />
                      </div>

                      <div className="ask-chips">
                        {QUICK_QUESTIONS.map((q) => (
                          <button
                            key={q}
                            type="button"
                            className="chip-btn"
                            onClick={() => void sendMessage(q)}
                            disabled={loading}
                          >
                            {q}
                          </button>
                        ))}
                      </div>

                      <form
                        className="ask-form"
                        onSubmit={(e: FormEvent) => {
                          e.preventDefault();
                          void sendMessage(chatInput);
                        }}
                      >
                        <input
                          className="ask-input"
                          type="text"
                          value={chatInput}
                          onChange={(e) => setChatInput(e.target.value)}
                          placeholder="Ask about this plan..."
                          aria-label="Ask Northstar"
                        />
                        <button
                          type="submit"
                          className="btn btn-violet btn-sm"
                          disabled={loading || !chatInput.trim()}
                        >
                          {loading ? "…" : "Ask"}
                        </button>
                      </form>
                    </section>

                    {/* Where the money goes */}
                    <section className="card-surface spend-card" aria-label="Where the money goes">
                      <h2 className="ask-title" style={{ fontSize: "0.94rem" }}>
                        Where the money goes
                      </h2>
                      <div className="spend-bars">
                        {items.map((item) => {
                          const sharePct = (item.spend_inr / totalSpend) * 100;
                          return (
                            <div key={item.creator_code}>
                              <div className="spend-row-top">
                                <strong>{item.creator_code}</strong>
                                <span>
                                  {formatInr(item.spend_inr)} ·{" "}
                                  {Number.isInteger(Math.round(sharePct * 10) / 10)
                                    ? Math.round(sharePct)
                                    : sharePct.toFixed(1)}
                                  %
                                </span>
                              </div>
                              <div className="spend-track">
                                <div
                                  className="spend-fill"
                                  style={{ width: `${Math.max(4, Math.min(100, sharePct))}%` }}
                                />
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  </aside>
                </div>
              )}
            </>
          )}
        </div>
      </main>

      {/* Desktop Footer */}
      <footer className="footer">
        <div className="container footer-inner">
          <span>
            YouNiverse (CC BY 4.0, Zenodo 4650046) · Data ends 2019 · Prices are simulated · Works
            offline
          </span>
          {data?.plan && (
            <div className="footer-actions">
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => void openFastForward()}
              >
                Verify later
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => void openStandout()}
              >
                How it holds up
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => void openLeakAudit()}
              >
                Data &amp; leak audit
              </button>
            </div>
          )}
        </div>
      </footer>

      {/* Mobile Bottom 3-Tab Navigation */}
      {data?.plan && (
        <nav className="mobile-nav" aria-label="Workspace sections">
          <button
            type="button"
            className={`mobile-tab ${mobileTab === "plan" ? "active" : ""}`}
            onClick={() => setMobileTab("plan")}
          >
            Plan
          </button>
          <button
            type="button"
            className={`mobile-tab ${mobileTab === "creators" ? "active" : ""}`}
            onClick={() => setMobileTab("creators")}
          >
            Creators
          </button>
          <button
            type="button"
            className={`mobile-tab ${mobileTab === "ask" ? "active" : ""}`}
            onClick={() => setMobileTab("ask")}
          >
            Ask
          </button>
        </nav>
      )}

      {/* Receipt modal */}
      {activeModal === "receipt" && receipt && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setActiveModal(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>{receipt.label}</h3>
              <Badge kind={receipt.badge} />
            </div>
            <div
              style={{
                fontSize: "2rem",
                fontWeight: 800,
                color: "var(--navy)",
                marginBottom: 10,
                fontVariantNumeric: "tabular-nums",
              }}
            >
              {receipt.formatted}
            </div>
            <div className="muted">
              <div>
                <strong>Ledger ID:</strong> <code>{receipt.id}</code>
              </div>
              <div>
                <strong>Source:</strong> {receipt.source}
              </div>
              <div>
                <strong>Exact value:</strong> <code>{String(receipt.value)}</code>
              </div>
            </div>
            <div style={{ marginTop: 16, textAlign: "right" }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setActiveModal(null)}
              >
                Close (Esc)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Fast-forward modal */}
      {activeModal === "fastforward" && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setActiveModal(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>What happened next (Apr–Jun 2019)</h3>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setActiveModal(null)}
              >
                Close
              </button>
            </div>
            {modalLoading ? (
              <p className="muted">Loading real later uploads…</p>
            ) : fastForward ? (
              <>
                <p className="muted" style={{ marginTop: 0 }}>
                  <em>{fastForward.disclaimer}</em>
                </p>
                {fastForward.note && <p>{fastForward.note}</p>}
                {fastForward.rows.length > 0 && (
                  <>
                    <div
                      style={{
                        background: "var(--surface-soft)",
                        borderRadius: 10,
                        padding: "10px 12px",
                        fontSize: "0.84rem",
                        marginBottom: 10,
                      }}
                    >
                      <strong>Forecast:</strong>{" "}
                      {formatCompact(fastForward.total_forecast_views)} views ·{" "}
                      <strong>Actual:</strong>{" "}
                      {formatCompact(fastForward.total_actual_views ?? 0)} views
                    </div>
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>Creator</th>
                          <th>Niche</th>
                          <th>Forecast</th>
                          <th>Actual</th>
                          <th>Result</th>
                        </tr>
                      </thead>
                      <tbody>
                        {fastForward.rows.map((r) => (
                          <tr key={r.creator_code}>
                            <td>
                              <strong>{r.creator_code}</strong>
                            </td>
                            <td>{r.topic || "—"}</td>
                            <td>{formatCompact(r.forecast_views)}</td>
                            <td>{formatCompact(r.actual_views)}</td>
                            <td>
                              <span className={`pill ${r.miss ? "pill-warn" : "pill-ok"}`}>
                                {r.miss ? "Miss" : "In range"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                )}
              </>
            ) : null}
          </div>
        </div>
      )}

      {/* Stress-test modal */}
      {activeModal === "standout" && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setActiveModal(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>How the plan holds up</h3>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setActiveModal(null)}
              >
                Close
              </button>
            </div>
            {modalLoading ? (
              <p className="muted">
                Running 300 simulated worlds across all 3 simulated price models…
              </p>
            ) : standout ? (
              <>
                {standout.stability && (
                  <div style={{ marginBottom: 14 }}>
                    <strong>Stability ({standout.stability.n_worlds} worlds)</strong>
                    <div className="muted" style={{ marginTop: 4 }}>
                      {standout.stability.creators.slice(0, 6).map((row) => (
                        <div key={row.creator_code}>{row.summary}</div>
                      ))}
                    </div>
                  </div>
                )}
                {standout.flip_points.length > 0 && (
                  <div style={{ marginBottom: 14 }}>
                    <strong>What would make us drop a creator</strong>
                    <div className="muted" style={{ marginTop: 4 }}>
                      {standout.flip_points.map((fp) => (
                        <div key={fp.creator_code}>{fp.summary}</div>
                      ))}
                    </div>
                  </div>
                )}
                {standout.tripwires.length > 0 && (
                  <div>
                    <strong>Tripwires (when to pause)</strong>
                    <div className="muted" style={{ marginTop: 4 }}>
                      {standout.tripwires.map((tw) => (
                        <div key={tw.creator_code}>{tw.rule}</div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </div>
        </div>
      )}

      {/* Leak audit modal */}
      {activeModal === "leak" && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setActiveModal(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>Data &amp; leak audit</h3>
              <Badge kind={leakReport?.all_automated_checks_passed ? "DATA" : "SIMULATED"} />
            </div>
            {modalLoading ? (
              <p className="muted">Loading audit report…</p>
            ) : leakReport ? (
              <>
                {leakReport.n_feature_rows && (
                  <p className="muted" style={{ marginTop: 0 }}>
                    Audited <strong>{leakReport.n_feature_rows.toLocaleString("en-IN")}</strong>{" "}
                    real YouNiverse feature rows.
                  </p>
                )}
                {leakReport.checks && Object.keys(leakReport.checks).length > 0 && (
                  <ul className="muted" style={{ paddingLeft: 18 }}>
                    {Object.entries(leakReport.checks).map(([k, ok]) => (
                      <li key={k}>
                        {ok ? "✓" : "✗"} <code>{k}</code>
                      </li>
                    ))}
                  </ul>
                )}
                <div style={{ marginTop: 12 }}>
                  <strong>Known limits we cannot fix</strong>
                  <ul className="muted" style={{ paddingLeft: 18, marginTop: 4 }}>
                    {leakReport.known_unfixable_leaks.map((leak) => (
                      <li key={leak.id}>{leak.summary}</li>
                    ))}
                  </ul>
                </div>
                <div style={{ marginTop: 16, textAlign: "right" }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setActiveModal(null)}
                  >
                    Close
                  </button>
                </div>
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
