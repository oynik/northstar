"use client";

import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { NorthstarLogo } from "@/components/NorthstarLogo";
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
  ScenarioSnapshot,
  StandoutResponse,
} from "@/lib/types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

const STARTER_PROMPTS = [
  "We are launching a sunscreen for college students and have ₹10 lakh",
  "Product for students with ₹3 lakh budget",
  "Plan a ₹6 lakh skincare launch — play safer",
];

const QUICK_CHIPS = [
  "Reduce budget to ₹2 lakh",
  "Are there any rising creators?",
  "Why not the biggest creator?",
  "Where does the money go?",
];

const AVATAR_COLORS = [
  "linear-gradient(135deg, #06b6d4, #3b82f6)",
  "linear-gradient(135deg, #6366f1, #8b5cf6)",
  "linear-gradient(135deg, #0ea5e9, #6366f1)",
  "linear-gradient(135deg, #8b5cf6, #ec4899)",
  "linear-gradient(135deg, #10b981, #06b6d4)",
  "linear-gradient(135deg, #4f46e5, #06b6d4)",
];

function formatInr(value: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatBudgetShort(value: number): string {
  if (value >= 10_000_000) return `₹${(value / 10_000_000).toFixed(value % 10_000_000 === 0 ? 0 : 1)}Cr`;
  if (value >= 100_000) return `₹${(value / 100_000).toFixed(value % 100_000 === 0 ? 0 : 1)}L`;
  if (value >= 1_000) return `₹${Math.round(value / 1_000)}K`;
  return formatInr(value);
}

function formatCompact(value: number): string {
  return new Intl.NumberFormat("en-IN", {
    notation: "compact",
    maximumFractionDigits: value >= 100_000 ? 1 : 0,
  }).format(value);
}

function avatarBg(code: string): string {
  const num = parseInt(code.replace(/\D/g, ""), 10) || 0;
  return AVATAR_COLORS[num % AVATAR_COLORS.length];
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
  const out: string[] = [];
  if (item.growth_4w !== null && item.growth_4w !== undefined && Math.abs(item.growth_4w * 100) >= 0.5) {
    const pct = item.growth_4w * 100;
    out.push(`Audience ${pct >= 0 ? "+" : ""}${pct.toFixed(1)}% in 4 weeks`);
  }
  out.push(`~${Math.round(item.views_per_1k_inr ?? 0).toLocaleString("en-IN")} views per ₹1,000`);
  const parts: string[] = [];
  if (item.posts_30d !== null && item.posts_30d !== undefined) {
    parts.push(`${item.posts_30d} uploads/30d`);
  }
  if (item.engagement_rate !== undefined) {
    parts.push(`${(item.engagement_rate * 100).toFixed(1)}% likes`);
  }
  if (parts.length) out.push(parts.join(" · "));
  return out.slice(0, 3);
}

function makeScenarioLabel(res: PlanResponse, isInitial: boolean): string {
  const b = res.brief?.budget_inr ?? 0;
  const g = res.brief?.goal;
  const goalHint = g === "safer" ? " · Safer" : g === "engagement" ? " · Likes" : "";
  return isInitial ? `Budget ${formatBudgetShort(b)}${goalHint}` : `Updated ${formatBudgetShort(b)}${goalHint}`;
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

const PIPELINE_STAGES = [
  { title: "Understanding brief", sub: "Brief intent parser" },
  { title: "Auditing creators", sub: "Clean-first safety filter" },
  { title: "Forecasting reach", sub: "LightGBM P10–P90 ranges" },
  { title: "Optimising budget", sub: "PuLP integer solver" },
];

interface PrePlanTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
}

const WORKSPACE_CACHE_KEY = "northstar.workspace.v1";

interface CachedWorkspace {
  scenarios: ScenarioSnapshot[];
  activeScenarioId: string | null;
  messages: ConversationMessage[];
  goalInput: string;
  approval: ApprovalRecord | null;
}

export default function HomePage() {
  const [goalInput, setGoalInput] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [prePlanTurns, setPrePlanTurns] = useState<PrePlanTurn[]>([]);
  const [isBuilding, setIsBuilding] = useState(false);
  const [pipelineStep, setPipelineStep] = useState(0);
  const [scenarios, setScenarios] = useState<ScenarioSnapshot[]>([]);
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [showAllCards, setShowAllCards] = useState(false);
  const [expandedReceipts, setExpandedReceipts] = useState<Record<string, boolean>>({});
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
  const [hydrated, setHydrated] = useState(false);
  const threadEndRef = useRef<HTMLDivElement | null>(null);
  const prePlanEndRef = useRef<HTMLDivElement | null>(null);

  const activeScenario = useMemo(
    () => scenarios.find((s) => s.id === activeScenarioId) ?? scenarios[scenarios.length - 1] ?? null,
    [scenarios, activeScenarioId],
  );
  const data = activeScenario?.data ?? null;

  // Restore saved workspace (scenario tabs, chat history, approval) after client hydration.
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(WORKSPACE_CACHE_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as Partial<CachedWorkspace>;
        if (Array.isArray(saved.scenarios) && saved.scenarios.length > 0) {
          setScenarios(saved.scenarios);
          setActiveScenarioId(saved.activeScenarioId ?? saved.scenarios[saved.scenarios.length - 1].id);
        }
        if (Array.isArray(saved.messages)) setMessages(saved.messages);
        if (typeof saved.goalInput === "string") setGoalInput(saved.goalInput);
        if (saved.approval) setApproval(saved.approval);
      }
    } catch {
      // Ignore corrupt cache entries.
    } finally {
      setHydrated(true);
    }
  }, []);

  // Save workspace changes to localStorage so reloads never wipe the manager's plans.
  useEffect(() => {
    if (!hydrated) return;
    try {
      if (scenarios.length === 0) {
        window.localStorage.removeItem(WORKSPACE_CACHE_KEY);
        return;
      }
      const payload: CachedWorkspace = {
        scenarios,
        activeScenarioId,
        messages,
        goalInput,
        approval,
      };
      window.localStorage.setItem(WORKSPACE_CACHE_KEY, JSON.stringify(payload));
    } catch {
      // Ignore storage quota errors gracefully.
    }
  }, [hydrated, scenarios, activeScenarioId, messages, goalInput, approval]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setActiveModal(null);
        setReceipt(null);
        setDrawerOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (drawerOpen && messages.length > 0) {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [messages, drawerOpen]);

  function pushScenario(res: PlanResponse, isInitial: boolean) {
    if (!res.plan || !res.brief) return;
    const id = `sc-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const snap: ScenarioSnapshot = {
      id,
      label: makeScenarioLabel(res, isInitial),
      sublabel: `${formatCompact(res.range?.p50 ?? res.plan.total_expected_views)} views · ${res.plan.items.length} creators`,
      budget_inr: res.brief.budget_inr,
      p50_views: res.range?.p50 ?? res.plan.total_expected_views,
      creator_count: res.plan.items.length,
      data: res,
    };
    const duplicate = !isInitial
      ? scenarios.find(
          (s) =>
            s.budget_inr === snap.budget_inr &&
            s.data.brief?.goal === res.brief?.goal &&
            s.creator_count === snap.creator_count &&
            s.p50_views === snap.p50_views,
        )
      : undefined;
    if (duplicate) {
      setActiveScenarioId(duplicate.id);
      setShowAllCards(false);
      return;
    }
    setScenarios((prev) => (isInitial ? [snap] : [...prev.slice(-4), snap]));
    setActiveScenarioId(id);
    setShowAllCards(false);
  }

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

  useEffect(() => {
    if (prePlanTurns.length > 0) {
      prePlanEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [prePlanTurns]);

  async function submitBrief(sentence: string, forcePlan = false) {
    const trimmed = sentence.trim();
    if (!trimmed && !forcePlan) {
      setError("Say hello or describe your product, audience, and budget in one sentence.");
      return;
    }
    const priorHistory = prePlanTurns.map((t) => ({ role: t.role, text: t.text }));
    const looksReady =
      forcePlan ||
      /₹|\blakh\b|\blac\b|\bcrore\b|\b\d{4,}/i.test(trimmed) ||
      /₹|\blakh\b|\blac\b|\bcrore\b|\b\d{4,}/i.test(
        priorHistory
          .filter((t) => t.role === "user")
          .map((t) => t.text)
          .join(" "),
      );

    if (trimmed) {
      setPrePlanTurns((prev) => [...prev, { id: `pu-${Date.now()}`, role: "user", text: trimmed }]);
    }
    setGoalInput("");
    setLoading(true);
    setError(null);

    let stepTimer: number | null = null;
    const startedAt = Date.now();
    if (looksReady) {
      setIsBuilding(true);
      setPipelineStep(0);
      stepTimer = window.setInterval(() => {
        setPipelineStep((prev) => (prev < 3 ? prev + 1 : 3));
      }, 420);
    }

    try {
      const payloadSentence = trimmed || "Build the plan from our conversation";
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/plan`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sentence: payloadSentence,
            history: priorHistory.length > 0 ? priorHistory : undefined,
            force_plan: forcePlan,
          }),
        }),
      );
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `API returned ${res.status}`);
      }
      const next = (await res.json()) as PlanResponse;
      if (next.intent === "chat" || !next.plan || !next.brief) {
        if (stepTimer) window.clearInterval(stepTimer);
        setIsBuilding(false);
        setPrePlanTurns((prev) => [
          ...prev,
          {
            id: `pa-${Date.now()}`,
            role: "assistant",
            text:
              next.chat_reply ||
              "Hi! Tell me your product, audience, and budget in one sentence to build a creator plan.",
          },
        ]);
        return;
      }

      // Let the Gemini shimmer + pipeline animation glide gracefully to completion.
      if (looksReady) {
        const elapsed = Date.now() - startedAt;
        if (elapsed < 1450) {
          await new Promise((resolve) => window.setTimeout(resolve, 1450 - elapsed));
        }
        setPipelineStep(3);
      } else {
        setIsBuilding(true);
        setPipelineStep(3);
        await new Promise((resolve) => window.setTimeout(resolve, 650));
      }

      setApproval(null);
      setMessages([]);
      setDrawerOpen(false);
      setExpandedReceipts({});
      setFastForward(null);
      setStandout(null);
      setPrePlanTurns([]);
      pushScenario(next, true);
      setGoalInput(payloadSentence);
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Could not reach the Northstar API";
      setError(
        `${raw.endsWith(".") ? raw : `${raw}.`} Check that FastAPI is running at ${API_BASE}.`,
      );
    } finally {
      if (stepTimer) window.clearInterval(stepTimer);
      setIsBuilding(false);
      setLoading(false);
    }
  }

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!data?.brief || !trimmed) return;
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: trimmed }]);
    setChatInput("");
    setDrawerOpen(true);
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
      if (next.approval) saveApproval(next.approval);
      const replyText = next.chat_reply || next.explanation;

      if (next.diff?.changed || next.action === "set_budget" || next.action === "set_goal") {
        pushScenario({ ...next, brief: next.new_brief }, false);
      }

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
      pushScenario(next, false);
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
    if (!data?.plan || !data.brief) return;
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
    setScenarios([]);
    setActiveScenarioId(null);
    setMessages([]);
    setDrawerOpen(false);
    setApproval(null);
    setPrePlanTurns([]);
    setIsBuilding(false);
    setError(null);
    setGoalInput("");
    try {
      window.localStorage.removeItem(WORKSPACE_CACHE_KEY);
    } catch {
      // Ignore storage errors.
    }
  }

  // Sort by highest expected contribution so the top 4 showcase cards are always the biggest impact.
  const allItems = useMemo(() => {
    const raw = data?.plan?.items ?? [];
    return [...raw].sort((a, b) => b.expected_views - a.expected_views);
  }, [data?.plan?.items]);

  const visibleItems = showAllCards ? allItems : allItems.slice(0, 4);
  const hiddenCount = Math.max(0, allItems.length - 4);
  const risingCount = allItems.filter((i) => i.is_rising_standout).length;
  const alternatives = data?.plan?.closest_alternatives ?? [];

  const sharedScaleMax = useMemo(() => {
    const highs = allItems.map((i) => {
      const mult = i.posts >= 2 ? 1.8 : 1.0;
      return Math.max(i.p90_views * mult, i.usual_views ?? i.recent_median_views);
    });
    return niceScaleMax(Math.max(100_000, ...highs));
  }, [allItems]);

  const heroRange = data?.range;
  const heroDotPct =
    heroRange && heroRange.p90 > heroRange.p10
      ? Math.max(
          4,
          Math.min(96, ((heroRange.p50 - heroRange.p10) / (heroRange.p90 - heroRange.p10)) * 100),
        )
      : 50;

  const productLabel = data?.brief
    ? data.brief.product.replace(/^\w/, (c) => c.toUpperCase())
    : "";
  const audienceLabel =
    data?.brief && data.brief.audience && data.brief.audience !== "general audience"
      ? `For ${data.brief.audience}`
      : "General audience";
  const goalLabel =
    data?.brief?.goal === "safer"
      ? "Safer reach (P25)"
      : data?.brief?.goal === "engagement"
        ? "Engagement (likes)"
        : "Max reach (views)";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <button type="button" className="brand-mark" onClick={resetToWelcome} aria-label="Northstar home">
            <NorthstarLogo size="sm" showWordmark active={loading || isBuilding} />
          </button>

          <div className="topbar-right">
            {data && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={resetToWelcome}>
                + New brief
              </button>
            )}
            {data?.plan && (
              <button
                type="button"
                className="btn btn-approve btn-sm"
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
              Thinking through real creator history…
            </div>
          )}

          {/* GEMINI LIQUID SHIMMER & LIVE PIPELINE ANIMATION */}
          {isBuilding ? (
            <section className="pipeline-stage-wrap" aria-live="polite" aria-label="Building plan">
              <div className="pipeline-rail">
                <div className="pipeline-beam" aria-hidden="true" />
                <div className="pipeline-title-row">
                  <div className="pipeline-heading">
                    <NorthstarLogo size="sm" active />
                    Northstar is assembling your creator plan…
                  </div>
                  <span className="muted">Real YouNiverse data · zero invented numbers</span>
                </div>
                <div className="pipeline-steps">
                  {PIPELINE_STAGES.map((stage, idx) => {
                    const state =
                      idx < pipelineStep ? "done" : idx === pipelineStep ? "active" : "";
                    return (
                      <div key={stage.title} className={`pipeline-step ${state}`}>
                        <span className="step-orb">
                          {idx < pipelineStep ? "✓" : idx + 1}
                        </span>
                        <div>
                          <div className="step-name">{stage.title}</div>
                          <div className="step-sub">{stage.sub}</div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="shimmer-hero" aria-hidden="true" />

              <div className="shimmer-grid" aria-hidden="true">
                {[0, 1, 2, 3].map((idx) => (
                  <div
                    key={idx}
                    className="shimmer-card"
                    style={{ animationDelay: `${idx * 180}ms` }}
                  >
                    <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
                      <div className="shimmer-circle" />
                      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
                        <div className="shimmer-bar" style={{ height: 14, width: "58%" }} />
                        <div className="shimmer-bar" style={{ height: 10, width: "42%" }} />
                      </div>
                    </div>
                    <div className="shimmer-bar" style={{ height: 68, width: "100%" }} />
                    <div className="shimmer-bar" style={{ height: 14, width: "68%" }} />
                    <div className="shimmer-bar" style={{ height: 8, width: "100%" }} />
                    <div className="shimmer-bar" style={{ height: 11, width: "86%" }} />
                    <div className="shimmer-bar" style={{ height: 11, width: "74%" }} />
                    <div
                      className="shimmer-bar"
                      style={{ height: 32, width: "100%", marginTop: "auto" }}
                    />
                  </div>
                ))}
              </div>
            </section>
          ) : !data ? (
            <section className="welcome-wrap" aria-label="Start a campaign">
              <div style={{ marginBottom: 14 }}>
                <NorthstarLogo size="lg" active={loading} />
              </div>
              <div className="welcome-badge">✦ Brand-first creator campaign co-pilot</div>
              <h1 className="welcome-title">One sentence in. Your best creator plan out.</h1>
              <p className="welcome-sub">
                Tell Northstar what you&apos;re launching, who it&apos;s for, and your budget.
                Chat naturally — when you&apos;re ready, we&apos;ll build the plan automatically.
              </p>

              {prePlanTurns.length === 0 ? (
                <form
                  className="welcome-composer"
                  onSubmit={(e: FormEvent) => {
                    e.preventDefault();
                    void submitBrief(goalInput);
                  }}
                >
                  <input
                    className="welcome-input"
                    type="text"
                    value={goalInput}
                    onChange={(e) => setGoalInput(e.target.value)}
                    placeholder="Try 'hi', 'we are launching stickers', or a full brief with ₹10 lakh"
                    aria-label="Campaign brief or greeting"
                  />
                  <button type="submit" className="btn btn-cyan" disabled={loading}>
                    {loading ? "Thinking…" : "Ask Northstar"}
                  </button>
                </form>
              ) : (
                <div className="preplan-chat-card" role="region" aria-label="Planning conversation">
                  <div className="preplan-thread" aria-live="polite">
                    {prePlanTurns.map((turn, idx) => (
                      <div
                        key={turn.id}
                        className={`preplan-bubble ${
                          turn.role === "user" ? "preplan-bubble-user" : "preplan-bubble-ai"
                        }`}
                      >
                        {turn.role === "assistant" && (
                          <span className="ai-avatar-badge">
                            <NorthstarLogo
                              size="xs"
                              active={loading || idx === prePlanTurns.length - 1}
                            />
                          </span>
                        )}
                        {turn.role === "assistant" && <strong>Northstar: </strong>}
                        {turn.text}
                      </div>
                    ))}
                    <div ref={prePlanEndRef} />
                  </div>

                  <form
                    className="preplan-composer"
                    onSubmit={(e: FormEvent) => {
                      e.preventDefault();
                      void submitBrief(goalInput);
                    }}
                  >
                    <input
                      className="welcome-input"
                      type="text"
                      value={goalInput}
                      onChange={(e) => setGoalInput(e.target.value)}
                      placeholder="Reply — e.g. 'yes, for college students with ₹5 lakh budget'"
                      aria-label="Reply to Northstar"
                      autoFocus
                    />
                    <button
                      type="submit"
                      className="btn btn-cyan btn-sm"
                      disabled={loading || !goalInput.trim()}
                    >
                      {loading ? "Thinking…" : "Reply"}
                    </button>
                  </form>

                  <div className="preplan-actions-row">
                    <span className="muted">
                      Keep chatting, or share your audience &amp; budget to launch the planner.
                    </span>
                    <button
                      type="button"
                      className="force-plan-btn"
                      onClick={() => void submitBrief(goalInput, true)}
                      disabled={loading}
                    >
                      ✦ Build plan now
                    </button>
                  </div>
                </div>
              )}

              <div className="starter-row">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-btn"
                    onClick={() => void submitBrief(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <div key={activeScenario?.id}>
              {approval && (
                <div className="alert alert-success" role="region" aria-label="Approval receipt">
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

              {data.plan && data.brief && (
                <>
                  {/* 1. UPPER DASHBOARD BAR */}
                  <section
                    className="upper-dashboard soothe-reveal"
                    aria-label="Campaign upper dashboard"
                  >
                    <div className="upper-row">
                      <div className="upper-left">
                        <div className="context-tags">
                          <span className="ctx-tag">
                            Product: <strong>{productLabel}</strong>
                          </span>
                          <span className="ctx-tag">
                            Audience: <strong>{audienceLabel}</strong>
                          </span>
                          <span className="ctx-tag">
                            Goal: <strong>{goalLabel}</strong>
                          </span>
                        </div>

                        <div className="upper-reach-row">
                          <button
                            type="button"
                            className="hero-figure-btn"
                            onClick={() => openLedgerKey("expected_views")}
                            title="Inspect source receipt"
                          >
                            <span className="hero-number">
                              {formatCompact(heroRange?.p50 ?? data.plan.total_expected_views)}
                            </span>
                            <span className="hero-unit">expected views</span>
                          </button>
                        </div>

                        {heroRange && (
                          <div className="upper-range">
                            <div className="upper-range-track">
                              <div
                                className="upper-range-dot"
                                style={{ left: `${heroDotPct}%` }}
                                aria-hidden="true"
                              />
                            </div>
                            <div className="upper-range-labels">
                              <span>Low {formatCompact(heroRange.p10)}</span>
                              <span>8 times in 10 · Middle {formatCompact(heroRange.p50)}</span>
                              <span>High {formatCompact(heroRange.p90)}</span>
                            </div>
                          </div>
                        )}
                      </div>

                      <div className="upper-right">
                        <button
                          type="button"
                          className="upper-kpi upper-kpi-budget"
                          onClick={() => openLedgerKey("total_spend")}
                        >
                          <div className="upper-kpi-val">{formatInr(data.brief.budget_inr)}</div>
                          <div className="upper-kpi-lbl">
                            {formatInr(data.plan.total_spend_inr)} planned · SIMULATED
                          </div>
                        </button>
                        <div className="upper-kpi" style={{ cursor: "default" }}>
                          <div className="upper-kpi-val">{allItems.length}</div>
                          <div className="upper-kpi-lbl">Creators</div>
                        </div>
                        <button
                          type="button"
                          className="upper-kpi"
                          onClick={() => openLedgerKey("total_posts")}
                        >
                          <div className="upper-kpi-val">{data.plan.total_posts}</div>
                          <div className="upper-kpi-lbl">Posts</div>
                        </button>
                        <div className="upper-kpi" style={{ cursor: "default" }}>
                          <div className="upper-kpi-val" style={{ color: "#6ee7b7" }}>
                            {(data.selected_flags ?? []).length}
                          </div>
                          <div className="upper-kpi-lbl">Flagged picks</div>
                        </div>
                      </div>
                    </div>

                    <div className="upper-chips">
                      <div className="upper-chip-group">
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
                        <span className="hero-chip hero-chip-ok">
                          ✓ Clean-first ({data.pool_flagged_count ?? 0} flagged held out)
                        </span>
                        {data.price_of_caution?.is_nonzero && (
                          <button
                            type="button"
                            className="hero-chip"
                            onClick={() => openLedgerKey("price_of_caution")}
                          >
                            Safety cost: {data.price_of_caution.formatted} views
                          </button>
                        )}
                      </div>

                      {data.question && (
                        <div className="goal-inline" role="group" aria-label="Switch goal">
                          <button
                            type="button"
                            className={`goal-seg ${data.brief.goal !== "engagement" ? "active" : ""}`}
                            onClick={() => void chooseGoal("reach")}
                            disabled={loading}
                          >
                            Reach
                          </button>
                          <button
                            type="button"
                            className={`goal-seg ${data.brief.goal === "engagement" ? "active" : ""}`}
                            onClick={() => void chooseGoal("engagement")}
                            disabled={loading}
                          >
                            Engagement
                          </button>
                        </div>
                      )}
                    </div>
                  </section>

                  {/* 2. SECTION HEADER + TOP-RIGHT SCENARIO TABS (budget-10L / later chat - budget 2L) */}
                  <div className="scenario-bar">
                    <div className="section-meta">
                      <h2>
                        Top {visibleItems.length} of {allItems.length} recommended creators
                      </h2>
                      <span className="section-caption">
                        {risingCount > 0
                          ? `${risingCount} rising standout${risingCount === 1 ? "" : "s"} won on merit · `
                          : ""}
                        Zero flagged picks · ranked by expected views
                      </span>
                    </div>

                    {scenarios.length > 0 && (
                      <div className="scenario-tabs" role="tablist" aria-label="Saved budget plans">
                        <div className="scenario-pills">
                          {scenarios.map((sc) => (
                            <button
                              key={sc.id}
                              type="button"
                              role="tab"
                              aria-selected={sc.id === activeScenario?.id}
                              className={`scenario-tab ${sc.id === activeScenario?.id ? "active" : ""}`}
                              onClick={() => {
                                setActiveScenarioId(sc.id);
                                setShowAllCards(false);
                              }}
                            >
                              <span className="scenario-tab-title">{sc.label}</span>
                              <span className="scenario-tab-sub">{sc.sublabel}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* 3. CENTER 4-COLUMN ANIMATED CREATOR CARDS */}
                  <section className="cards-row" aria-label="Recommended creator cards">
                    {visibleItems.map((item, idx) => {
                      const digits = item.creator_code.replace(/\D/g, "");
                      const mult = item.posts >= 2 ? 1.8 : 1.0;
                      const low = item.p10_views * mult;
                      const high = item.p90_views * mult;
                      const leftPct = Math.max(0, Math.min(95, (low / sharedScaleMax) * 100));
                      const widthPct = Math.max(
                        6,
                        Math.min(100 - leftPct, ((high - low) / sharedScaleMax) * 100),
                      );
                      const dotVal = item.usual_views ?? item.recent_median_views;
                      const dotPct = Math.max(
                        3,
                        Math.min(97, (dotVal / sharedScaleMax) * 100),
                      );
                      const mom = item.momentum;
                      const momCls =
                        mom === null || mom === undefined
                          ? "mom-flat"
                          : mom >= 1.1
                            ? "mom-up"
                            : mom < 0.85
                              ? "mom-down"
                              : "mom-flat";
                      const bullets = buildCardBullets(item);
                      const isReceiptOpen = Boolean(expandedReceipts[item.creator_code]);

                      return (
                        <article
                          key={item.creator_code}
                          className="creator-card"
                          style={{ animationDelay: `${Math.min(idx, 8) * 60}ms` }}
                        >
                          <div className="card-head">
                            <div className="card-id">
                              <span
                                className="avatar-tile"
                                style={{ background: avatarBg(item.creator_code) }}
                              >
                                {digits}
                              </span>
                              <div style={{ minWidth: 0 }}>
                                <div className="creator-code">{item.creator_code}</div>
                                <div className="creator-sub">
                                  {item.tier} · {item.topic}
                                </div>
                              </div>
                            </div>
                            {item.is_rising_standout && (
                              <span className="rising-pill">↗ Rising</span>
                            )}
                          </div>

                          <div className="card-hero-stat">
                            <div>
                              <div className="card-big-num">{formatCompact(dotVal)}</div>
                              <div className="card-big-lbl">typical views / post</div>
                            </div>
                            <span className={`mom-pill ${momCls}`}>
                              {mom !== null && mom !== undefined ? `${mom.toFixed(2)}×` : "—"}
                            </span>
                          </div>

                          <div className="card-fee-row">
                            <span className="card-fee-val">{formatInr(item.spend_inr)}</span>
                            <span className="card-fee-posts">
                              {item.posts} post{item.posts === 1 ? "" : "s"} · SIMULATED
                            </span>
                          </div>

                          <div>
                            <div className="card-range-head">
                              <span>Likely, 8 in 10</span>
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

                          <div className="card-status">
                            ✓ Clean pick ·{" "}
                            {item.format && item.format !== "Mixed format"
                              ? item.format
                              : item.confidence_label || "Verified"}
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
                              </div>
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </section>

                  {/* STACKED CARD DECK TOGGLE WHEN >4 CREATORS */}
                  {hiddenCount > 0 && (
                    <div className="stack-deck-wrap">
                      <button
                        type="button"
                        className="stack-deck-btn"
                        onClick={() => setShowAllCards((v) => !v)}
                      >
                        <span>
                          {showAllCards
                            ? "Collapse extra creators back into stack"
                            : `+${hiddenCount} more clean creator${hiddenCount === 1 ? "" : "s"} stacked in this plan`}
                        </span>
                        <span style={{ color: "var(--cyan-deep)" }}>
                          {showAllCards ? "Stack ▴" : "Fan out ▾"}
                        </span>
                      </button>
                    </div>
                  )}

                  {/* COMPACT COLLAPSIBLE ALTERNATIVES & FOOTER */}
                  <section className="secondary-section">
                    <details>
                      <summary className="skipped-toggle">
                        <span>
                          Who we skipped &amp; held out ({data.plan.skipped_creators.length} other
                          candidates · {data.pool_flagged_count ?? 0} flagged &ldquo;worth
                          checking&rdquo;)
                        </span>
                        <span className="muted">Inspect ▾</span>
                      </summary>
                      <div className="skipped-list">
                        {alternatives.map((alt) => (
                          <div key={alt.creator_code} className="skipped-row">
                            <div style={{ minWidth: 0, flex: 1 }}>
                              <strong>{alt.creator_code}</strong>{" "}
                              <span className="muted">
                                · {alt.highlight_tag} · {alt.topic}
                              </span>
                              <div className="muted">{alt.reason}</div>
                            </div>
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() => void sendMessage(`Why not ${alt.creator_code}?`)}
                            >
                              Ask why
                            </button>
                          </div>
                        ))}
                      </div>
                    </details>

                    <div className="footer-strip">
                      <span>
                        YouNiverse (CC BY 4.0, Zenodo 4650046) · Data ends 2019 · Prices are
                        SIMULATED · Works offline (DEMO_OFFLINE=1)
                      </span>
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
                    </div>
                  </section>
                </>
              )}
            </div>
          )}
        </div>
      </main>

      {/* 4. FLOATING BOTTOM CYAN CHATBOT BAR (matching wireframe) */}
      {data?.plan && (
        <div className="bottom-chat-dock" aria-label="Ask Northstar command bar">
          {drawerOpen && messages.length > 0 && (
            <div className="chat-drawer" role="region" aria-label="Conversation reply">
              <div className="chat-drawer-head">
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <NorthstarLogo size="xs" active={loading} />
                  Northstar assistant · answers from data &amp; ledger
                </span>
                <button
                  type="button"
                  className="details-link"
                  onClick={() => setDrawerOpen(false)}
                >
                  Hide ×
                </button>
              </div>
              <div className="chat-drawer-body" aria-live="polite">
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`bubble ${m.role === "user" ? "bubble-user" : "bubble-assistant"}`}
                  >
                    {m.text}
                    {m.diff?.changed && (
                      <div>
                        <span className="diff-pill">
                          New tab saved above
                          {m.diff.spend_delta_inr !== 0
                            ? ` · ${m.diff.spend_delta_inr > 0 ? "+" : ""}${formatInr(m.diff.spend_delta_inr)}`
                            : ""}
                        </span>
                      </div>
                    )}
                  </div>
                ))}
                <div ref={threadEndRef} />
              </div>
            </div>
          )}

          <div className="quick-row">
            {QUICK_CHIPS.map((q) => (
              <button
                key={q}
                type="button"
                className="quick-chip"
                onClick={() => void sendMessage(q)}
                disabled={loading}
              >
                {q}
              </button>
            ))}
          </div>

          <form
            className="bottom-ask-bar"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void sendMessage(chatInput);
            }}
          >
            <button
              type="submit"
              className="ask-pill-btn"
              disabled={loading || !chatInput.trim()}
            >
              {loading ? "…" : "ask"}
            </button>
            <input
              className="bottom-ask-input"
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onFocus={() => {
                if (messages.length > 0) setDrawerOpen(true);
              }}
              placeholder="Ask anything, say hi, or change the plan — e.g. 'reduce budget to 2 lakh'"
              aria-label="Ask Northstar"
            />
          </form>
        </div>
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
