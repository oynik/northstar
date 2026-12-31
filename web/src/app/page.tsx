"use client";

import { FormEvent, useEffect, useState } from "react";

type ProvenanceBadge = "MODEL" | "DATA" | "MANAGER" | "SIMULATED";

interface PlanBrief {
  sentence: string;
  budget_inr: number;
  budget_assumed: boolean;
  matched_budget_text: string | null;
  rules: {
    max_share_per_creator: number;
    max_posts: number;
    second_post_multiplier: number;
  };
  assumed: string[];
}

interface PlanItem {
  creator_code: string;
  posts: number;
  unit_price_inr: number;
  spend_inr: number;
  recent_median_views: number;
  expected_views: number;
  followers: number;
  engagement_rate: number;
  price_label: ProvenanceBadge;
  views_label: ProvenanceBadge;
}

interface SkippedCreator {
  creator_code: string;
  unit_price_inr: number;
  recent_median_views: number;
  reason: string;
  price_label: ProvenanceBadge;
}

interface PlanPayload {
  total_spend_inr: number;
  remaining_budget_inr: number;
  total_expected_views: number;
  total_posts: number;
  items: PlanItem[];
  skipped_creators: SkippedCreator[];
  method: string;
  model_version: string;
  is_test_fixture: boolean;
  fixture_notice: string;
}

interface PlanResponse {
  brief: PlanBrief;
  plan: PlanPayload;
}

interface ApprovalRecord {
  approval_id: string;
  plan_hash: string;
  model_version: string;
  approved_at: string;
  is_test_fixture: boolean;
  storage_note: string;
  brief: PlanBrief;
  plan: PlanPayload;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";
const STORAGE_KEY = "northstar.approvals.v1";

const EXAMPLE_GOALS = [
  "Promote our sunscreen to college students with ₹10 lakh",
  "Launch campaign on a ₹6 lakh budget",
  "Reach skincare shoppers (no budget mentioned)",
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
        : "badge badge-data";
  return <span className={cls}>{kind}</span>;
}

export default function HomePage() {
  const [sentence, setSentence] = useState(EXAMPLE_GOALS[0]);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [approval, setApproval] = useState<ApprovalRecord | null>(null);
  const [savedCount, setSavedCount] = useState(0);
  const [loadingPlan, setLoadingPlan] = useState(false);
  const [loadingApprove, setLoadingApprove] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const list = JSON.parse(raw) as ApprovalRecord[];
        setSavedCount(list.length);
        if (list.length > 0) {
          setApproval(list[0]);
        }
      }
    } catch {
      // Ignore corrupt browser storage entries.
    }
  }, []);

  async function handlePlanSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = sentence.trim();
    if (!trimmed) {
      setError("Enter a short sentence describing your campaign goal and budget.");
      return;
    }

    setLoadingPlan(true);
    setError(null);
    setApproval(null);

    try {
      const res = await fetch(`${API_BASE}/api/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sentence: trimmed }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `API returned ${res.status}`);
      }
      const data = (await res.json()) as PlanResponse;
      setResult(data);
    } catch (err) {
      const rawMessage =
        err instanceof Error ? err.message : "Could not reach the Northstar API";
      const message = rawMessage.endsWith(".") ? rawMessage : `${rawMessage}.`;
      setError(
        `${message} Check that the FastAPI server is running at ${API_BASE}.`,
      );
    } finally {
      setLoadingPlan(false);
    }
  }

  async function handleApprove() {
    if (!result) return;
    setLoadingApprove(true);
    setError(null);

    try {
      const res = await fetch(`${API_BASE}/api/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: result.brief, plan: result.plan }),
      });
      if (!res.ok) {
        throw new Error(`Approval failed (${res.status})`);
      }
      const record = (await res.json()) as ApprovalRecord;
      setApproval(record);

      try {
        const existingRaw = window.localStorage.getItem(STORAGE_KEY);
        const existing = existingRaw
          ? (JSON.parse(existingRaw) as ApprovalRecord[])
          : [];
        const updated = [record, ...existing].slice(0, 20);
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
        setSavedCount(updated.length);
      } catch {
        // Storage may be unavailable in private browsing.
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not approve plan.");
    } finally {
      setLoadingApprove(false);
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

  return (
    <div className="page-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <div className="brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/northstar-logo.png"
              alt="Northstar"
              className="brand-logo"
            />
          </div>
          <span className="phase-pill">Phase 1 · Walking skeleton</span>
        </div>
      </header>

      <div className="fixture-banner" role="note">
        <div className="container">
          <strong>Test fixture mode:</strong> This skeleton uses the 7 made-up
          creators from Chapter 15 of the textbook. All prices are{" "}
          <strong>SIMULATED</strong>. Trained models and PuLP optimisation arrive
          in Phases 4–5.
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
            <form className="goal-form" onSubmit={handlePlanSubmit}>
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
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={loadingPlan}
                >
                  {loadingPlan ? "Building plan…" : "Build plan"}
                </button>
              </div>
              <div className="examples">
                <span>Try:</span>
                {EXAMPLE_GOALS.map((example) => (
                  <button
                    key={example}
                    type="button"
                    className="chip"
                    onClick={() => setSentence(example)}
                  >
                    {example}
                  </button>
                ))}
              </div>
            </form>

            {error && (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            )}
          </section>

          {!result && !loadingPlan && (
            <section className="section">
              <div className="alert alert-info">
                Enter a campaign sentence above and click{" "}
                <strong>Build plan</strong> to generate a fixture plan from
                recent-median views.
                {savedCount > 0
                  ? ` You have ${savedCount} saved approval record(s) in this browser.`
                  : ""}
              </div>
            </section>
          )}

          {result && (
            <>
              <section className="section" aria-label="Plan summary">
                <div className="section-header">
                  <h2>Recommended fixture plan</h2>
                  <span className="approve-meta">
                    {result.brief.budget_assumed ? (
                      <>
                        Budget assumed (<Badge kind="MANAGER" /> default){" "}
                      </>
                    ) : (
                      <>
                        Parsed budget: &ldquo;{result.brief.matched_budget_text}
                        &rdquo;
                      </>
                    )}{" "}
                    · Cap {Math.round(result.brief.rules.max_share_per_creator * 100)}
                    % per creator · Max {result.brief.rules.max_posts} posts
                  </span>
                </div>

                <div className="summary-grid">
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Budget</span>
                      <Badge kind="MANAGER" />
                    </div>
                    <div className="stat-value">
                      {formatInr(result.brief.budget_inr)}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Planned spend</span>
                      <Badge kind="SIMULATED" />
                    </div>
                    <div className="stat-value">
                      {formatInr(result.plan.total_spend_inr)}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Unallocated</span>
                      <Badge kind="SIMULATED" />
                    </div>
                    <div className="stat-value">
                      {formatInr(result.plan.remaining_budget_inr)}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Recent-median views</span>
                      <Badge kind="DATA" />
                    </div>
                    <div className="stat-value">
                      {formatCompact(result.plan.total_expected_views)}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">
                      <span>Total posts</span>
                      <Badge kind="DATA" />
                    </div>
                    <div className="stat-value">{result.plan.total_posts}</div>
                  </div>
                </div>
              </section>

              <section className="section" aria-label="Selected creators">
                <div className="section-header">
                  <h2>Selected creators ({result.plan.items.length})</h2>
                  <span className="approve-meta">
                    Second post uses 0.8× recent median (overlap policy)
                  </span>
                </div>

                {result.plan.items.length === 0 ? (
                  <div className="alert alert-error">
                    No creator fits inside this budget and creator cap. Try a
                    larger budget.
                  </div>
                ) : (
                  <div className="cards-grid">
                    {result.plan.items.map((item) => (
                      <article key={item.creator_code} className="creator-card">
                        <div className="creator-head">
                          <span className="creator-code">
                            {item.creator_code}
                          </span>
                          <span className="posts-pill">
                            {item.posts} {item.posts === 1 ? "post" : "posts"}
                          </span>
                        </div>
                        <div className="metric-row">
                          <span className="metric-label">Spend</span>
                          <span className="metric-value">
                            {formatInr(item.spend_inr)}
                            <Badge kind={item.price_label} />
                          </span>
                        </div>
                        <div className="metric-row">
                          <span className="metric-label">Expected views</span>
                          <span className="metric-value">
                            {formatCompact(item.expected_views)}
                            <Badge kind={item.views_label} />
                          </span>
                        </div>
                        <div className="metric-row">
                          <span className="metric-label">Followers</span>
                          <span className="metric-value">
                            {formatCompact(item.followers)}
                          </span>
                        </div>
                        <div className="metric-row">
                          <span className="metric-label">Engagement rate</span>
                          <span className="metric-value">
                            {(item.engagement_rate * 100).toFixed(1)}%
                          </span>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </section>

              {result.plan.skipped_creators.length > 0 && (
                <section className="section" aria-label="Not selected">
                  <div className="section-header">
                    <h2>
                      Not selected ({result.plan.skipped_creators.length})
                    </h2>
                  </div>
                  <div className="skipped-list">
                    {result.plan.skipped_creators.map((row) => (
                      <div key={row.creator_code} className="skipped-item">
                        <div>
                          <strong>{row.creator_code}</strong> ·{" "}
                          {formatInr(row.unit_price_inr)}{" "}
                          <Badge kind={row.price_label} />
                        </div>
                        <span className="approve-meta">{row.reason}</span>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              <section className="section card" aria-label="Approve plan">
                <div className="approve-bar">
                  <div>
                    <strong>Approve this plan</strong>
                    <div className="approve-meta">
                      Generates a deterministic SHA-256 record stored in your
                      browser (with JSON download).
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-approve"
                    onClick={handleApprove}
                    disabled={loadingApprove || result.plan.items.length === 0}
                  >
                    {loadingApprove ? "Saving…" : "Approve plan"}
                  </button>
                </div>
              </section>
            </>
          )}

          {approval && (
            <section
              className="section alert alert-success"
              aria-label="Approval record"
            >
              <div className="approve-bar">
                <div>
                  <strong>Saved approval: {approval.approval_id}</strong>
                  <div className="mono">SHA-256: {approval.plan_hash}</div>
                  <div>
                    Model: {approval.model_version} · {approval.approved_at}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => downloadRecord(approval)}
                >
                  Download JSON
                </button>
              </div>
            </section>
          )}
        </div>
      </main>

      <footer className="footer">
        <div className="container footer-inner">
          <span>Data citation: YouNiverse (CC BY 4.0, Zenodo 4650046)</span>
          <span>Data ends 2019 · Prices are SIMULATED</span>
          <span>Phase 1 runs offline on test fixture figures</span>
        </div>
      </footer>
    </div>
  );
}
