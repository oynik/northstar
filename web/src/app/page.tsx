"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import type {
  ApprovalRecord,
  CampaignBrief,
  ChatResponse,
  ConversationMessage,
  FastForwardResponse,
  GoalMode,
  LeakReportResponse,
  LedgerEntry,
  PlanResponse,
  ProvenanceBadge,
  StandoutResponse,
} from "@/lib/types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

const STARTER_PROMPTS = [
  "We are launching a sunscreen for college students and have ₹10 lakh",
  "Plan a ₹6 lakh skincare launch — play safer",
  "Promote a beauty product with ₹8 lakh focused on engagement",
];

const FOLLOWUP_CHIPS = [
  "What is their content niche?",
  "Why not the biggest creator?",
  "Are these creators safe?",
  "Cut budget to ₹6 lakh",
  "Play safer",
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
    maximumFractionDigits: 1,
  }).format(value);
}

function Badge({ kind }: { kind: ProvenanceBadge }) {
  const cls =
    kind === "SIMULATED"
      ? "badge badge-simulated"
      : kind === "MANAGER"
        ? "badge badge-manager"
        : kind === "MODEL"
          ? "badge badge-model"
          : "badge badge-data";
  return <span className={cls}>{kind}</span>;
}

function storageKeyFor(modelVersion: string): string {
  return `northstar.approvals.v2.${modelVersion}`;
}

export default function HomePage() {
  const [goalInput, setGoalInput] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [data, setData] = useState<PlanResponse | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>({});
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
    setExpandedCards({});
    setFastForward(null);
    setStandout(null);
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
      // Restore approval only if it belongs to this exact artifact/model version.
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
      const raw =
        err instanceof Error ? err.message : "Could not reach the Northstar API";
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
              ? "Updated the plan to prioritise audience response (expected likes) over raw reach."
              : "Updated the plan to prioritise maximum expected reach (views).",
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
      setError(err instanceof Error ? err.message : "Could not load leak report.");
    } finally {
      setModalLoading(false);
    }
  }

  function openReceipt(key: string) {
    const hit = data?.ledger
      ? Object.values(data.ledger).find((entry) => entry.key === key)
      : undefined;
    if (hit) {
      setReceipt(hit);
      setActiveModal("receipt");
    }
  }

  function downloadRecord(record: ApprovalRecord) {
    const blob = new Blob([JSON.stringify(record, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${record.approval_id.toLowerCase()}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  function resetToStart() {
    setData(null);
    setMessages([]);
    setApproval(null);
    setError(null);
    setChatInput("");
    setGoalInput("");
  }

  const rangeMax = data?.range ? Math.max(data.range.p90 * 1.12, 1) : 1;
  const p10Pct = data?.range ? (data.range.p10 / rangeMax) * 100 : 0;
  const p50Pct = data?.range ? (data.range.p50 / rangeMax) * 100 : 0;
  const p90Pct = data?.range ? (data.range.p90 / rangeMax) * 100 : 0;

  const alternatives = data?.plan?.closest_alternatives || [];
  const altCodes = new Set(alternatives.map((a) => a.creator_code));
  const otherSkipped = (data?.plan?.skipped_creators || []).filter(
    (s) => !altCodes.has(s.creator_code),
  );

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <div className="brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/northstar-logo.png" alt="Northstar" className="brand-logo" />
          </div>
          <span className="topbar-note">Prices simulated · Data ends 2019</span>
        </div>
      </header>

      <main className="main">
        <div className="container">
          {!data ? (
            <section className="welcome-wrap" aria-label="Start campaign brief">
              <h1 className="welcome-title">
                Tell me what you&apos;re launching and your budget.
              </h1>
              <p className="welcome-sub">
                One sentence, zero filters. Northstar analyses past creator
                performance, picks the right mix, explains every choice in plain
                English, and adapts when you push back.
              </p>

              <form
                className="composer-card"
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  void submitBrief(goalInput || STARTER_PROMPTS[0]);
                }}
              >
                <input
                  id="goal-input"
                  type="text"
                  className="composer-input"
                  aria-label="Campaign goal and budget"
                  value={goalInput}
                  onChange={(e) => setGoalInput(e.target.value)}
                  placeholder="We are launching a sunscreen for college students and have ₹10 lakh"
                  maxLength={500}
                  autoFocus
                />
                <button type="submit" className="btn btn-primary" disabled={loading}>
                  {loading ? "Planning…" : "Build plan"}
                </button>
              </form>

              <div className="starter-row">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-btn"
                    onClick={() => void submitBrief(prompt)}
                    disabled={loading}
                  >
                    {prompt}
                  </button>
                ))}
              </div>

              {slowNotice && (
                <div className="alert alert-warn" role="status">
                  Server is waking up. Hang tight for a moment…
                </div>
              )}
              {error && (
                <div className="alert alert-error" role="alert">
                  {error}
                </div>
              )}
            </section>
          ) : (
            <>
              {/* Quiet brief readout — NO filter bar */}
              <div className="understood-bar">
                <div>
                  <span className="understood-label">Understood:</span>
                  {data.understood_summary ||
                    `${data.brief.product} for ${data.brief.audience} · ${formatInr(data.brief.budget_inr)}`}
                </div>
                <button type="button" className="link-btn" onClick={resetToStart}>
                  Start new brief
                </button>
              </div>

              {slowNotice && (
                <div className="alert alert-warn" role="status">
                  Updating your plan…
                </div>
              )}
              {error && (
                <div className="alert alert-error" role="alert">
                  {error}
                </div>
              )}

              {/* Single optional clarifying question (only when >= 5% difference) */}
              {data.question && (
                <section className="question-card" aria-label="Clarifying question">
                  <div>
                    <div className="question-text">{data.question.prompt}</div>
                    <div className="question-sub">{data.question.policy_note}</div>
                  </div>
                  <div className="btn-row">
                    {data.question.options.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        className={`btn btn-sm ${
                          data.brief.goal === opt.value ? "btn-primary" : "btn-ghost"
                        }`}
                        onClick={() => void chooseGoal(opt.value)}
                        disabled={loading}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {data.infeasible && (
                <div className="alert alert-error" role="alert">
                  <strong>No feasible plan:</strong> {data.infeasible.reason}{" "}
                  {data.infeasible.suggestion}
                </div>
              )}

              {data.plan && (
                <>
                  {/* Headline plan summary — ONE consistent expected reach figure */}
                  <section className="card plan-hero" aria-label="Recommended plan summary">
                    <div className="plan-kpis">
                      <div>
                        <div className="kpi-label">
                          <span>Expected reach</span>
                          <Badge kind={data.plan.is_test_fixture ? "DATA" : "MODEL"} />
                        </div>
                        <button
                          type="button"
                          className="receipt-btn kpi-value"
                          onClick={() => openReceipt("expected_views")}
                        >
                          {formatCompact(data.range?.p50 ?? data.plan.total_expected_views)}
                        </button>
                      </div>
                      <div>
                        <div className="kpi-label">
                          <span>Total spend</span>
                          <Badge kind="SIMULATED" />
                        </div>
                        <button
                          type="button"
                          className="receipt-btn kpi-value"
                          onClick={() => openReceipt("total_spend")}
                        >
                          {formatInr(data.plan.total_spend_inr)}
                        </button>
                      </div>
                      <div>
                        <div className="kpi-label">
                          <span>Lineup</span>
                          <Badge kind="MODEL" />
                        </div>
                        <button
                          type="button"
                          className="receipt-btn kpi-value"
                          onClick={() => openReceipt("total_posts")}
                        >
                          {data.plan.items.length} creators · {data.plan.total_posts} posts
                        </button>
                      </div>
                    </div>

                    {data.range && (
                      <div className="range-section">
                        <div className="range-head">
                          <span>
                            Likely outcome range (<strong>{data.range.plain_label}</strong>)
                          </span>
                          <span className="muted">Click any figure for its source</span>
                        </div>
                        <div className="range-track" aria-hidden="true">
                          <div
                            className="range-fill"
                            style={{
                              left: `${p10Pct}%`,
                              width: `${Math.max(3, p90Pct - p10Pct)}%`,
                            }}
                          />
                          <div className="range-dot" style={{ left: `${p50Pct}%` }} />
                        </div>
                        <div className="range-ticks">
                          <button
                            type="button"
                            className="receipt-btn"
                            onClick={() => openReceipt("range_p10")}
                          >
                            Low: {formatCompact(data.range.p10)}
                          </button>
                          <button
                            type="button"
                            className="receipt-btn"
                            onClick={() => openReceipt("expected_views")}
                          >
                            Median: {formatCompact(data.range.p50)}
                          </button>
                          <button
                            type="button"
                            className="receipt-btn"
                            onClick={() => openReceipt("range_p90")}
                          >
                            High: {formatCompact(data.range.p90)}
                          </button>
                        </div>
                      </div>
                    )}

                    <p className="plan-note">{data.explanation}</p>

                    {data.price_of_caution?.is_nonzero && (
                      <div className="caution-note">
                        <strong>Price of caution:</strong> Safety rules trimmed{" "}
                        {data.price_of_caution.formatted} expected views in exchange for
                        more trustworthy creator picks.
                      </div>
                    )}
                  </section>

                  {/* Recommended creators — calm, plain-English stories */}
                  <section className="section" aria-label="Recommended creators">
                    <div className="section-head">
                      <h2>Recommended creators</h2>
                      <span className="muted">
                        Balanced across large, mid-tier &amp; rising creators
                      </span>
                    </div>

                    <div className="pick-list">
                      {data.plan.items.map((item) => {
                        const isOpen = Boolean(expandedCards[item.creator_code]);
                        const postMult = item.posts >= 2 ? 1.8 : 1.0;
                        const lowR = Math.round(item.p10_views * postMult);
                        const highR = Math.round(item.p90_views * postMult);
                        const aspects = item.reasoning_aspects;

                        return (
                          <article key={item.creator_code} className="pick-card">
                            <div className="pick-top">
                              <div className="pick-identity">
                                <span className="pick-code">{item.creator_code}</span>
                                <span className="pick-niche">
                                  {item.topic || "General"}
                                  {item.format && item.format !== "Mixed format"
                                    ? ` · ${item.format}`
                                    : ""}
                                </span>
                                {item.tier && <span className="pill">{item.tier}</span>}
                                <span className="pill pill-navy">
                                  {item.posts} {item.posts === 1 ? "post" : "posts"}
                                </span>
                              </div>
                              <div className="pick-cost">
                                <button
                                  type="button"
                                  className="receipt-btn pick-spend"
                                  onClick={() => openReceipt(`spend_${item.creator_code}`)}
                                >
                                  {formatInr(item.spend_inr)}
                                  <Badge kind={item.price_label} />
                                </button>
                              </div>
                            </div>

                            <div className="pick-range-line">
                              <button
                                type="button"
                                className="receipt-btn"
                                onClick={() => openReceipt(`views_${item.creator_code}`)}
                              >
                                <strong>
                                  {formatCompact(lowR)} – {formatCompact(highR)} views
                                </strong>
                                <span className="muted">(8 times in 10)</span>
                                <Badge kind={item.views_label} />
                              </button>
                              {item.confidence_label && (
                                <span className="pill">{item.confidence_label}</span>
                              )}
                              <span
                                className={`pill ${
                                  item.audit_status === "Worth checking"
                                    ? "pill-warn"
                                    : "pill-ok"
                                }`}
                              >
                                {item.audit_status || "No flags"}
                              </span>
                            </div>

                            <p className="pick-story">
                              {item.reasoning_story || item.arbitration_reason}
                            </p>

                            <button
                              type="button"
                              className="link-btn"
                              onClick={() =>
                                setExpandedCards((prev) => ({
                                  ...prev,
                                  [item.creator_code]: !prev[item.creator_code],
                                }))
                              }
                            >
                              {isOpen ? "Hide details ▴" : "See numbers & source ▾"}
                            </button>

                            {isOpen && aspects && (
                              <div className="details-grid">
                                <div className="detail-item">
                                  <strong>Niche &amp; format</strong>
                                  {aspects.niche_and_format}
                                </div>
                                <div className="detail-item">
                                  <strong>Audience &amp; usual views</strong>
                                  {aspects.audience_and_usual}
                                </div>
                                <div className="detail-item">
                                  <strong>Momentum &amp; growth</strong>
                                  {aspects.momentum_and_growth}
                                </div>
                                <div className="detail-item">
                                  <strong>Engagement</strong>
                                  {aspects.engagement}
                                </div>
                                <div className="detail-item">
                                  <strong>Consistency &amp; range</strong>
                                  {aspects.consistency_and_confidence}
                                </div>
                                <div className="detail-item">
                                  <strong>Value for money</strong>
                                  {aspects.value_and_cost}
                                </div>
                                <div className="detail-item">
                                  <strong>Safety &amp; trust check</strong>
                                  {aspects.trust_and_safety}
                                </div>
                                {item.top_factors.length > 0 && (
                                  <div className="detail-item">
                                    <strong>Top model drivers</strong>
                                    {item.top_factors
                                      .map(
                                        (f) =>
                                          `${f.direction === "up" ? "↑" : "↓"} ${f.label}`,
                                      )
                                      .join(" · ")}
                                  </div>
                                )}
                              </div>
                            )}
                          </article>
                        );
                      })}
                    </div>
                  </section>

                  {/* Top 3 closest alternatives only — no 27-row dump */}
                  {alternatives.length > 0 && (
                    <section className="section" aria-label="Closest alternatives">
                      <div className="section-head">
                        <h2>Not picked (top alternatives)</h2>
                        {(data.pool_flagged_count ?? 0) > 0 && (
                          <span className="muted">
                            {data.pool_flagged_count} other candidates flagged as
                            &ldquo;worth checking&rdquo;
                          </span>
                        )}
                      </div>

                      <div className="alt-list">
                        {alternatives.map((alt) => (
                          <div key={alt.creator_code} className="alt-card">
                            <div style={{ flex: "1 1 360px" }}>
                              <div className="pick-identity">
                                <strong>{alt.creator_code}</strong>
                                {alt.topic && (
                                  <span className="pick-niche">
                                    {alt.topic}
                                    {alt.format && alt.format !== "Mixed format"
                                      ? ` · ${alt.format}`
                                      : ""}
                                  </span>
                                )}
                                {alt.highlight_tag && (
                                  <span className="pill">{alt.highlight_tag}</span>
                                )}
                                <span className="muted">
                                  {formatInr(alt.unit_price_inr)}{" "}
                                  <Badge kind={alt.price_label} />
                                </span>
                              </div>
                              <div className="alt-reason">{alt.reason}</div>
                            </div>
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() =>
                                void sendMessage(`Why not ${alt.creator_code}?`)
                              }
                              disabled={loading}
                            >
                              Ask why not
                            </button>
                          </div>
                        ))}
                      </div>

                      {otherSkipped.length > 0 && (
                        <details className="disclosure-details">
                          <summary>
                            Show {otherSkipped.length} other candidates considered
                          </summary>
                          <table className="compact-table">
                            <thead>
                              <tr>
                                <th>Creator</th>
                                <th>Niche</th>
                                <th>Fee</th>
                                <th>Why skipped</th>
                              </tr>
                            </thead>
                            <tbody>
                              {otherSkipped.map((row) => (
                                <tr key={row.creator_code}>
                                  <td>
                                    <strong>{row.creator_code}</strong>
                                  </td>
                                  <td>
                                    {row.topic || "General"}
                                    {row.tier ? ` (${row.tier})` : ""}
                                  </td>
                                  <td>{formatInr(row.unit_price_inr)}</td>
                                  <td>
                                    {row.reason}{" "}
                                    <button
                                      type="button"
                                      className="link-btn"
                                      onClick={() =>
                                        void sendMessage(`Why not ${row.creator_code}?`)
                                      }
                                    >
                                      Ask
                                    </button>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </details>
                      )}
                    </section>
                  )}

                  {/* Ask anything conversation thread */}
                  <section className="section" aria-label="Ask questions or adjust plan">
                    <div className="section-head">
                      <h2>Ask a question or change the plan</h2>
                      <span className="muted">Answers come straight from data &amp; ledger</span>
                    </div>

                    <div className="chat-card">
                      {messages.length > 0 && (
                        <div className="thread">
                          {messages.map((msg) => (
                            <div
                              key={msg.id}
                              className={
                                msg.role === "user" ? "bubble-user" : "bubble-bot"
                              }
                            >
                              {msg.text}
                              {msg.diff?.changed && (
                                <div className="diff-pill">
                                  Plan updated · Spend change:{" "}
                                  {msg.diff.spend_delta_inr >= 0 ? "+" : ""}
                                  {formatInr(msg.diff.spend_delta_inr)}
                                  {msg.diff.creators.length > 0
                                    ? ` · ${msg.diff.creators
                                        .map(
                                          (c) =>
                                            `${c.creator_code} (${c.before_posts}→${c.after_posts})`,
                                        )
                                        .join(", ")}`
                                    : ""}
                                </div>
                              )}
                            </div>
                          ))}
                          <div ref={threadEndRef} />
                        </div>
                      )}

                      <form
                        className="composer-card"
                        style={{ maxWidth: "100%", boxShadow: "none" }}
                        onSubmit={(e: FormEvent) => {
                          e.preventDefault();
                          void sendMessage(chatInput);
                        }}
                      >
                        <input
                          type="text"
                          className="composer-input"
                          aria-label="Ask a question or request a change"
                          value={chatInput}
                          onChange={(e) => setChatInput(e.target.value)}
                          placeholder="Ask anything — e.g. 'What is their content niche?' or 'Cut budget to ₹6 lakh'"
                          maxLength={500}
                        />
                        <button
                          type="submit"
                          className="btn btn-primary btn-sm"
                          disabled={loading || !chatInput.trim()}
                        >
                          {loading ? "Thinking…" : "Ask"}
                        </button>
                      </form>

                      <div className="followup-chips">
                        {FOLLOWUP_CHIPS.map((chip) => (
                          <button
                            key={chip}
                            type="button"
                            className="followup-chip"
                            onClick={() => void sendMessage(chip)}
                            disabled={loading}
                          >
                            {chip}
                          </button>
                        ))}
                      </div>
                    </div>
                  </section>

                  {/* Calm bottom actions */}
                  <section className="section">
                    <div className="action-bar">
                      <div className="btn-row">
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
                      <button
                        type="button"
                        className="btn btn-approve"
                        onClick={() => void handleApprove()}
                        disabled={loading}
                      >
                        {approval ? "Approved ✓" : "Approve plan"}
                      </button>
                    </div>

                    {approval && (
                      <div className="alert alert-success" role="region" aria-label="Approval record">
                        <div className="pick-top" style={{ alignItems: "center" }}>
                          <div>
                            <strong>Saved approval: {approval.approval_id}</strong>
                            <div className="mono">SHA-256: {approval.plan_hash}</div>
                            <div className="muted">
                              {approval.model_version} · {approval.approved_at}
                            </div>
                          </div>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => downloadRecord(approval)}
                          >
                            Download JSON
                          </button>
                        </div>
                      </div>
                    )}
                  </section>
                </>
              )}
            </>
          )}
        </div>
      </main>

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
            <div className="kpi-value" style={{ marginBottom: 10 }}>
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
                    <div className="understood-bar" style={{ marginBottom: 10 }}>
                      <span>
                        <strong>Forecast:</strong>{" "}
                        {formatCompact(fastForward.total_forecast_views)} views ·{" "}
                        <strong>Actual:</strong>{" "}
                        {formatCompact(fastForward.total_actual_views ?? 0)} views
                      </span>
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
              <Badge
                kind={leakReport?.all_automated_checks_passed ? "DATA" : "SIMULATED"}
              />
            </div>
            {modalLoading ? (
              <p className="muted">Loading audit report…</p>
            ) : leakReport ? (
              <>
                {leakReport.n_feature_rows && (
                  <p className="muted" style={{ marginTop: 0 }}>
                    Audited{" "}
                    <strong>
                      {leakReport.n_feature_rows.toLocaleString("en-IN")}
                    </strong>{" "}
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

      <footer className="footer">
        <div className="container footer-inner">
          <span>YouNiverse (CC BY 4.0, Zenodo 4650046)</span>
          <span>Data ends 2019 · Prices are SIMULATED</span>
          <span>Works offline (DEMO_OFFLINE=1)</span>
        </div>
      </footer>
    </div>
  );
}
