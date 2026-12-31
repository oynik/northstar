"use client";

import { FormEvent, useEffect, useState } from "react";
import type {
  ApprovalRecord,
  CampaignBrief,
  ChatResponse,
  FastForwardResponse,
  GoalMode,
  LeakReportResponse,
  LedgerEntry,
  PlanDiff,
  PlanResponse,
  ProvenanceBadge,
  StandoutResponse,
} from "@/lib/types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";
const STORAGE_KEY = "northstar.approvals.v1";

const EXAMPLE_GOALS = [
  "Promote our sunscreen to college students with ₹10 lakh",
  "Launch campaign on a ₹6 lakh budget",
  "Play safer with ₹10 lakh for skincare",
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

export default function HomePage() {
  const [sentence, setSentence] = useState(EXAMPLE_GOALS[0]);
  const [chatInput, setChatInput] = useState("");
  const [data, setData] = useState<PlanResponse | null>(null);
  const [diff, setDiff] = useState<PlanDiff | null>(null);
  const [lastAction, setLastAction] = useState<string | null>(null);
  const [approval, setApproval] = useState<ApprovalRecord | null>(null);
  const [fastForward, setFastForward] = useState<FastForwardResponse | null>(
    null,
  );
  const [standout, setStandout] = useState<StandoutResponse | null>(null);
  const [leakReport, setLeakReport] = useState<LeakReportResponse | null>(null);
  const [receipt, setReceipt] = useState<LedgerEntry | null>(null);
  const [loading, setLoading] = useState(false);
  const [slowNotice, setSlowNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedCount, setSavedCount] = useState(0);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const list = JSON.parse(raw) as ApprovalRecord[];
        setSavedCount(list.length);
        if (list.length > 0) setApproval(list[0]);
      }
    } catch {
      // Ignore unavailable or invalid browser storage.
    }
  }, []);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setReceipt(null);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  async function withSlowNotice<T>(fn: () => Promise<T>): Promise<T> {
    setSlowNotice(false);
    const timer = window.setTimeout(() => setSlowNotice(true), 4000);
    try {
      return await fn();
    } finally {
      window.clearTimeout(timer);
      setSlowNotice(false);
    }
  }

  async function requestPlan(payload: { sentence?: string; brief?: CampaignBrief }) {
    setLoading(true);
    setError(null);
    setFastForward(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/plan`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
      );
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `API returned ${res.status}`);
      }
      const next = (await res.json()) as PlanResponse;
      setData(next);
      setDiff(null);
      setLastAction(null);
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

  async function sendChat(message: string) {
    if (!data?.brief || !message.trim()) return;
    setLoading(true);
    setError(null);
    setFastForward(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ brief: data.brief, message: message.trim() }),
        }),
      );
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `Chat failed (${res.status})`);
      }
      const next = (await res.json()) as ChatResponse;
      setData({ ...next, brief: next.new_brief });
      setDiff(next.diff);
      setLastAction(next.action);
      if (next.approval) {
        saveApproval(next.approval);
      }
      setChatInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat request failed.");
    } finally {
      setLoading(false);
    }
  }

  function saveApproval(record: ApprovalRecord) {
    setApproval(record);
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      const list = raw ? (JSON.parse(raw) as ApprovalRecord[]) : [];
      const updated = [record, ...list].slice(0, 20);
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
      setSavedCount(updated.length);
    } catch {
      // Storage disabled.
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
      const record = (await res.json()) as ApprovalRecord;
      saveApproval(record);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleFastForward() {
    if (!data?.plan) return;
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/fastforward`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ plan: data.plan, brief: data.brief }),
        }),
      );
      if (!res.ok) throw new Error(`Fast-forward failed (${res.status})`);
      setFastForward((await res.json()) as FastForwardResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fast-forward failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleStandout() {
    if (!data?.brief) return;
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() =>
        fetch(`${API_BASE}/api/standout`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ brief: data.brief, n_worlds: 300 }),
        }),
      );
      if (!res.ok) throw new Error(`Stress-test failed (${res.status})`);
      setStandout((await res.json()) as StandoutResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stress-test failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleLeakAudit() {
    setLoading(true);
    setError(null);
    try {
      const res = await withSlowNotice(() => fetch(`${API_BASE}/api/leak-report`));
      if (!res.ok) throw new Error(`Leak report failed (${res.status})`);
      setLeakReport((await res.json()) as LeakReportResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load leak report.");
    } finally {
      setLoading(false);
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

  function openLedgerReceipt(
    key: string,
    fallback?: { label: string; formatted: string; badge: ProvenanceBadge; source: string; value: number },
  ) {
    if (data?.ledger) {
      const hit = Object.values(data.ledger).find((entry) => entry.key === key);
      if (hit) {
        setReceipt(hit);
        return;
      }
    }
    if (fallback) {
      setReceipt({ id: "inline", key, ...fallback });
    }
  }

  function updateGoal(goal: GoalMode) {
    if (!data?.brief) return;
    void requestPlan({
      brief: {
        ...data.brief,
        goal,
        assumed: data.brief.assumed.filter((a) => a !== "goal"),
      },
    });
  }

  function handleGoalSubmit(e: FormEvent) {
    e.preventDefault();
    if (!sentence.trim()) {
      setError("Enter a short sentence describing your campaign goal and budget.");
      return;
    }
    void requestPlan({ sentence: sentence.trim() });
  }

  const rangeMax = data?.range ? Math.max(data.range.p90 * 1.15, 1) : 1;
  const p10Pct = data?.range ? (data.range.p10 / rangeMax) * 100 : 0;
  const p50Pct = data?.range ? (data.range.p50 / rangeMax) * 100 : 0;
  const p90Pct = data?.range ? (data.range.p90 / rangeMax) * 100 : 0;

  return (
    <div className="page-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <div className="brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/northstar-logo.png" alt="Northstar" className="brand-logo" />
          </div>
          <div className="topbar-meta">
            <span className="phase-pill">Phase 8 · Co-pilot</span>
            {savedCount > 0 && (
              <span className="muted">{savedCount} saved approval(s)</span>
            )}
          </div>
        </div>
      </header>

      <div className="fixture-banner" role="note">
        <div className="container">
          <strong>Disclosure:</strong>{" "}
          {data?.plan?.fixture_notice ||
            "Prices are SIMULATED. Click any badged figure to inspect its source receipt."}
        </div>
      </div>

      <main className="main">
        <div className="container">
          <section className="hero">
            <h1>Turn one sentence into an auditable creator plan.</h1>
            <p>
              Others tell you whom to pick; Northstar shows what you give up, how
              sure we are, and how the plan can break.
            </p>
          </section>

          <section className="card" aria-label="Campaign brief">
            <form className="goal-form" onSubmit={handleGoalSubmit}>
              <label htmlFor="goal-input" className="goal-label">
                Describe your campaign goal and budget
              </label>
              <div className="goal-row">
                <input
                  id="goal-input"
                  type="text"
                  className="goal-input"
                  value={sentence}
                  onChange={(e) => setSentence(e.target.value)}
                  placeholder="Promote our sunscreen to college students with ₹10 lakh"
                  maxLength={500}
                />
                <button type="submit" className="btn btn-primary" disabled={loading}>
                  {loading ? "Solving…" : "Build plan"}
                </button>
              </div>
              <div className="examples">
                <span>Try:</span>
                {EXAMPLE_GOALS.map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    className="chip"
                    onClick={() => setSentence(ex)}
                  >
                    {ex}
                  </button>
                ))}
              </div>
            </form>

            {data?.brief && (
              <div className="assumptions-bar" aria-label="Editable assumptions">
                <span className="assumptions-label">Assumptions:</span>
                {(["reach", "safer", "engagement"] as GoalMode[]).map((g) => (
                  <button
                    key={g}
                    type="button"
                    className={`chip ${data.brief.goal === g ? "chip-active" : ""}`}
                    onClick={() => updateGoal(g)}
                    disabled={loading}
                  >
                    Goal: {g === "safer" ? "Play safer (P25)" : g}
                  </button>
                ))}
                <button
                  type="button"
                  className="chip"
                  onClick={() =>
                    void requestPlan({
                      brief: {
                        ...data.brief,
                        rules: {
                          ...data.brief.rules,
                          max_share_per_creator:
                            data.brief.rules.max_share_per_creator === 0.4 ? 0.6 : 0.4,
                        },
                      },
                    })
                  }
                  disabled={loading}
                >
                  Cap: {Math.round(data.brief.rules.max_share_per_creator * 100)}%
                </button>
                <span className="chip">Budget: {formatInr(data.brief.budget_inr)}</span>
                <span className="chip">
                  Go-live: {data.brief.go_live}
                </span>
              </div>
            )}

            {slowNotice && (
              <div className="alert alert-warn" role="status">
                Server is waking up (free hosts sleep when idle). Hold tight…
              </div>
            )}
            {error && (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            )}
          </section>

          {data?.question && (
            <section className="question-card" aria-label="Clarifying question">
              <div>
                <strong>One question that changes the plan:</strong>{" "}
                {data.question.prompt}{" "}
                <span className="muted">({data.question.policy_note})</span>
              </div>
              <div className="question-actions">
                {data.question.options.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    className={`btn btn-sm ${
                      data.brief.goal === opt.value ? "btn-primary" : "btn-secondary"
                    }`}
                    onClick={() => updateGoal(opt.value)}
                    disabled={loading}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </section>
          )}

          {data?.infeasible && (
            <div className="alert alert-error" role="alert">
              <strong>No feasible plan:</strong> {data.infeasible.reason}{" "}
              <span>
                Conflicting rule: <code>{data.infeasible.conflicting_rule}</code>.{" "}
                {data.infeasible.suggestion}
              </span>
            </div>
          )}

          {!data && !loading && (
            <div className="alert alert-info">
              Enter a campaign sentence above and click <strong>Build plan</strong> to
              run the PuLP optimiser, Monte Carlo range simulation, and audit checks.
            </div>
          )}

          {data?.plan && (
            <div className="workspace-grid">
              <div>
                <div className="section-header">
                  <h2>Recommended plan</h2>
                  <span className="muted">
                    Click any figure for its source receipt · Solver: {data.plan.method}
                  </span>
                </div>

                <div className="summary-grid">
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Budget</span>
                      <Badge kind="MANAGER" />
                    </div>
                    <div className="stat-value">
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("budget_inr")}
                      >
                        {formatInr(data.brief.budget_inr)}
                      </button>
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Planned spend</span>
                      <Badge kind="SIMULATED" />
                    </div>
                    <div className="stat-value">
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("total_spend")}
                      >
                        {formatInr(data.plan.total_spend_inr)}
                      </button>
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Expected views</span>
                      <Badge kind={data.plan.is_test_fixture ? "DATA" : "MODEL"} />
                    </div>
                    <div className="stat-value">
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("expected_views")}
                      >
                        {formatCompact(data.plan.total_expected_views)}
                      </button>
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Total posts</span>
                      <Badge kind="MODEL" />
                    </div>
                    <div className="stat-value">
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("total_posts")}
                      >
                        {data.plan.total_posts}
                      </button>
                    </div>
                  </div>
                </div>

                {data.range && (
                  <div className="range-box" aria-label="Plan view range">
                    <div className="section-header" style={{ marginBottom: 0 }}>
                      <strong style={{ fontSize: "0.9rem", color: "var(--navy)" }}>
                        Expected outcome range ({data.range.plain_label})
                      </strong>
                      <span className="muted">
                        Correlated Monte Carlo ({data.range.n_draws} draws, ρ=
                        {data.range.rho.toFixed(2)})
                      </span>
                    </div>
                    <div className="range-track" aria-hidden="true">
                      <div
                        className="range-fill"
                        style={{
                          left: `${p10Pct}%`,
                          width: `${Math.max(2, p90Pct - p10Pct)}%`,
                        }}
                      />
                      <div className="range-dot" style={{ left: `${p50Pct}%` }} />
                    </div>
                    <div className="range-labels">
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("range_p10")}
                      >
                        Low: {formatCompact(data.range.p10)}
                      </button>
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("expected_views")}
                      >
                        <strong>Median: {formatCompact(data.range.p50)}</strong>
                      </button>
                      <button
                        type="button"
                        className="receipt-btn"
                        onClick={() => openLedgerReceipt("range_p90")}
                      >
                        High: {formatCompact(data.range.p90)}
                      </button>
                    </div>
                  </div>
                )}

                <div className="cards-grid">
                  {data.plan.items.map((item) => (
                    <article key={item.creator_code} className="creator-card">
                      <div className="creator-head">
                        <span className="creator-code">{item.creator_code}</span>
                        <span className="posts-pill">
                          {item.posts} {item.posts === 1 ? "post" : "posts"}
                        </span>
                      </div>
                      <div className="metric-row">
                        <span className="metric-label">Spend</span>
                        <button
                          type="button"
                          className="receipt-btn metric-value"
                          onClick={() => openLedgerReceipt(`spend_${item.creator_code}`)}
                        >
                          {formatInr(item.spend_inr)}
                          <Badge kind={item.price_label} />
                        </button>
                      </div>
                      <div className="metric-row">
                        <span className="metric-label">Expected views</span>
                        <button
                          type="button"
                          className="receipt-btn metric-value"
                          onClick={() => openLedgerReceipt(`views_${item.creator_code}`)}
                        >
                          {formatCompact(item.expected_views)}
                          <Badge kind={item.views_label} />
                        </button>
                      </div>
                      <div className="metric-row">
                        <span className="metric-label">Engagement rate</span>
                        <span className="metric-value">
                          {(item.engagement_rate * 100).toFixed(1)}%
                        </span>
                      </div>
                      {item.top_factors.length > 0 && (
                        <div className="factor-row">
                          {item.top_factors.map((f) => (
                            <span key={f.feature} className="factor-chip">
                              {f.direction === "up" ? "↑" : "↓"} {f.label}
                            </span>
                          ))}
                        </div>
                      )}
                    </article>
                  ))}
                </div>

                {data.plan.skipped_creators.length > 0 && (
                  <div style={{ marginTop: 20 }}>
                    <div className="section-header">
                      <h2>Not selected ({data.plan.skipped_creators.length})</h2>
                    </div>
                    <div className="skipped-list">
                      {data.plan.skipped_creators.map((row) => (
                        <div key={row.creator_code} className="skipped-item">
                          <div>
                            <strong>{row.creator_code}</strong> ·{" "}
                            {formatInr(row.unit_price_inr)}{" "}
                            <Badge kind={row.price_label} />
                            <div className="muted">{row.reason}</div>
                          </div>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => void sendChat(`Why not ${row.creator_code}?`)}
                            disabled={loading}
                          >
                            Why not {row.creator_code}?
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="card" style={{ marginTop: 18 }}>
                  <div className="approve-bar">
                    <div>
                      <strong>Approve or fast-forward</strong>
                      <div className="muted">
                        Saved in browser storage with deterministic SHA-256 hash.
                      </div>
                    </div>
                    <div className="question-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => void handleStandout()}
                        disabled={loading}
                      >
                        Stress-test (300 worlds)
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => void handleLeakAudit()}
                        disabled={loading}
                      >
                        Leak audit
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => void handleFastForward()}
                        disabled={loading}
                      >
                        Fast-forward
                      </button>
                      <button
                        type="button"
                        className="btn btn-approve btn-sm"
                        onClick={() => void handleApprove()}
                        disabled={loading}
                      >
                        Approve plan
                      </button>
                    </div>
                  </div>
                </div>

                {standout && (
                  <div className="card" style={{ marginTop: 14 }} aria-label="Stress test results">
                    <h3 className="panel-title">
                      How the plan holds up ({standout.stability?.n_worlds ?? 0} worlds)
                    </h3>
                    {standout.stability && (
                      <div className="muted" style={{ marginBottom: 10 }}>
                        {standout.stability.creators.slice(0, 5).map((row) => (
                          <div key={row.creator_code}>
                            <strong>{row.creator_code}:</strong> {row.summary}{" "}
                            <Badge kind={standout.stability!.price_label} />
                          </div>
                        ))}
                      </div>
                    )}
                    {standout.flip_points.length > 0 && (
                      <div style={{ marginBottom: 10 }}>
                        <strong style={{ fontSize: "0.86rem", color: "var(--navy)" }}>
                          Flip points
                        </strong>
                        {standout.flip_points.map((fp) => (
                          <div key={fp.creator_code} className="muted">
                            {fp.summary}
                          </div>
                        ))}
                      </div>
                    )}
                    {standout.tripwires.length > 0 && (
                      <div>
                        <strong style={{ fontSize: "0.86rem", color: "var(--navy)" }}>
                          Tripwires
                        </strong>
                        {standout.tripwires.map((tw) => (
                          <div key={tw.creator_code} className="muted">
                            {tw.rule}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {leakReport && (
                  <div className="card" style={{ marginTop: 14 }} aria-label="Leak audit panel">
                    <div className="section-header" style={{ marginBottom: 6 }}>
                      <h3 className="panel-title" style={{ margin: 0 }}>
                        Leak audit panel
                      </h3>
                      <Badge
                        kind={
                          leakReport.all_automated_checks_passed === true ? "DATA" : "SIMULATED"
                        }
                      />
                    </div>
                    {leakReport.note && (
                      <p className="muted" style={{ margin: "0 0 8px" }}>
                        {leakReport.note}
                      </p>
                    )}
                    <div className="muted">
                      <strong>Known unfixable leaks:</strong>
                      <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
                        {leakReport.known_unfixable_leaks.map((leak) => (
                          <li key={leak.id}>{leak.summary}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}

                {fastForward && (
                  <div className="alert alert-info" role="region" aria-label="Fast-forward results">
                    <strong>Fast-forward check</strong> —{" "}
                    <em>{fastForward.disclaimer}</em>
                    {fastForward.note && <div style={{ marginTop: 6 }}>{fastForward.note}</div>}
                    {fastForward.rows.length > 0 && (
                      <table className="diff-table">
                        <thead>
                          <tr>
                            <th>Creator</th>
                            <th>Forecast</th>
                            <th>Actual</th>
                            <th>Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {fastForward.rows.map((r) => (
                            <tr key={r.creator_code}>
                              <td>{r.creator_code}</td>
                              <td>{formatCompact(r.forecast_views)}</td>
                              <td>{formatCompact(r.actual_views)}</td>
                              <td>{r.miss ? "Miss" : "In range"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                )}

                {approval && (
                  <div className="alert alert-success" role="region" aria-label="Approval record">
                    <div className="approve-bar">
                      <div>
                        <strong>Saved approval: {approval.approval_id}</strong>
                        <div className="mono">SHA-256: {approval.plan_hash}</div>
                        <div className="muted">
                          {approval.model_version} · {approval.approved_at}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => downloadRecord(approval)}
                      >
                        Download JSON
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <aside className="side-stack" aria-label="Reasoning and pushback">
                <div className="card">
                  <h3 className="panel-title">Summary (ledger-verified)</h3>
                  <p className="explanation-text">{data.explanation}</p>
                  <span className="firewall-tag">
                    {data.firewall_ok
                      ? "Number firewall: verified"
                      : "Number firewall: fallback template"}
                  </span>
                </div>

                {data.price_of_caution && (
                  <div className="card">
                    <h3 className="panel-title">Price of caution</h3>
                    <button
                      type="button"
                      className="receipt-btn"
                      onClick={() => openLedgerReceipt("price_of_caution")}
                    >
                      <strong style={{ fontSize: "1.2rem", color: "var(--navy)" }}>
                        {data.price_of_caution.formatted} views
                      </strong>
                      <Badge kind="MODEL" />
                    </button>
                    <p className="muted" style={{ margin: "6px 0 0" }}>
                      Exact difference between the un-arbitrated solve and the
                      safety-arbitrated solve.
                    </p>
                  </div>
                )}

                {data.plan.why_not && (
                  <div className="card">
                    <h3 className="panel-title">
                      What you give up ({data.plan.why_not.creator_code})
                    </h3>
                    {data.plan.why_not.feasible ? (
                      <>
                        <p className="explanation-text">
                          Forcing <strong>{data.plan.why_not.creator_code}</strong> in
                          loses{" "}
                          <strong>
                            {formatCompact(data.plan.why_not.value_lost || 0)} views
                          </strong>
                          .
                        </p>
                        {data.plan.why_not.allocation_diff && (
                          <table className="diff-table">
                            <thead>
                              <tr>
                                <th>Creator</th>
                                <th>Before</th>
                                <th>Forced</th>
                              </tr>
                            </thead>
                            <tbody>
                              {Object.entries(data.plan.why_not.allocation_diff).map(
                                ([code, d]) => (
                                  <tr key={code}>
                                    <td>{code}</td>
                                    <td>{d.before}</td>
                                    <td>{d.after}</td>
                                  </tr>
                                ),
                              )}
                            </tbody>
                          </table>
                        )}
                      </>
                    ) : (
                      <p className="explanation-text">{data.plan.why_not.reason}</p>
                    )}
                  </div>
                )}

                {diff?.changed && (
                  <div className="card">
                    <h3 className="panel-title">
                      Before / after diff {lastAction ? `(${lastAction})` : ""}
                    </h3>
                    <div className="muted">
                      Spend delta: {diff.spend_delta_inr >= 0 ? "+" : ""}
                      {formatInr(diff.spend_delta_inr)}
                    </div>
                    {diff.creators.length > 0 && (
                      <table className="diff-table">
                        <thead>
                          <tr>
                            <th>Creator</th>
                            <th>Before</th>
                            <th>After</th>
                          </tr>
                        </thead>
                        <tbody>
                          {diff.creators.map((c) => (
                            <tr key={c.creator_code}>
                              <td>{c.creator_code}</td>
                              <td>{c.before_posts}</td>
                              <td>{c.after_posts}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                )}

                <div className="card">
                  <h3 className="panel-title">Push back or adjust</h3>
                  <p className="muted" style={{ margin: 0 }}>
                    Try &ldquo;Cut budget to ₹6 lakh&rdquo;, &ldquo;Play safer&rdquo;,
                    &ldquo;Why not C-01?&rdquo;, or &ldquo;Avoid political&rdquo;.
                  </p>
                  <form
                    className="chat-form"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void sendChat(chatInput);
                    }}
                  >
                    <input
                      type="text"
                      className="chat-input"
                      aria-label="Push back on plan"
                      value={chatInput}
                      onChange={(e) => setChatInput(e.target.value)}
                      placeholder="Cut budget to ₹6 lakh"
                      maxLength={500}
                    />
                    <button
                      type="submit"
                      className="btn btn-primary btn-sm"
                      disabled={loading || !chatInput.trim()}
                    >
                      Re-plan
                    </button>
                  </form>
                </div>

                {data.flags.length > 0 && (
                  <div className="card">
                    <h3 className="panel-title">Worth checking</h3>
                    {data.flags.map((f, i) => (
                      <div key={`${f.creator_code}-${i}`} className="muted" style={{ marginBottom: 6 }}>
                        <strong>{f.creator_code}:</strong> {f.message}{" "}
                        <Badge kind={f.badge} />
                      </div>
                    ))}
                  </div>
                )}
              </aside>
            </div>
          )}
        </div>
      </main>

      {receipt && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Figure receipt"
          onClick={() => setReceipt(null)}
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="section-header">
              <h3 className="panel-title" style={{ margin: 0 }}>
                {receipt.label}
              </h3>
              <Badge kind={receipt.badge} />
            </div>
            <div className="stat-value" style={{ marginBottom: 10 }}>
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
                <strong>Raw value:</strong> <code>{String(receipt.value)}</code>
              </div>
            </div>
            <div style={{ marginTop: 14, textAlign: "right" }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setReceipt(null)}
              >
                Close (Esc)
              </button>
            </div>
          </div>
        </div>
      )}

      <footer className="footer">
        <div className="container footer-inner">
          <span>Data citation: YouNiverse (CC BY 4.0, Zenodo 4650046)</span>
          <span>Data ends 2019 · Prices are SIMULATED</span>
          <span>Works offline (DEMO_OFFLINE=1)</span>
        </div>
      </footer>
    </div>
  );
}
