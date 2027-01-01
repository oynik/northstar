"use client";

import { PointerEvent } from "react";
import type { PlanItem, ProvenanceBadge } from "@/lib/types";

const SPINE_THEMES = [
  {
    spine: "linear-gradient(180deg, #a78bfa 0%, #60a5fa 55%, #22d3ee 100%)",
    orb: "linear-gradient(135deg, #22d3ee 0%, #6366f1 100%)",
    accent: "#a5b4fc",
    glow: "rgba(99, 102, 241, 0.35)",
  },
  {
    spine: "linear-gradient(180deg, #22d3ee 0%, #34d399 58%, #fde047 100%)",
    orb: "linear-gradient(135deg, #06b6d4 0%, #10b981 100%)",
    accent: "#67e8f9",
    glow: "rgba(6, 182, 212, 0.36)",
  },
  {
    spine: "linear-gradient(180deg, #f472b6 0%, #c084fc 52%, #60a5fa 100%)",
    orb: "linear-gradient(135deg, #ec4899 0%, #8b5cf6 100%)",
    accent: "#f0abfc",
    glow: "rgba(192, 132, 252, 0.38)",
  },
  {
    spine: "linear-gradient(180deg, #fbbf24 0%, #fb7185 52%, #818cf8 100%)",
    orb: "linear-gradient(135deg, #f59e0b 0%, #f43f5e 100%)",
    accent: "#fcd34d",
    glow: "rgba(251, 146, 60, 0.34)",
  },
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

interface CreatorCardProps {
  item: PlanItem;
  rank: number;
  sharedScaleMax: number;
  isReceiptOpen: boolean;
  onToggleReceipt: () => void;
  onOpenLedger: (key: string) => void;
  animationDelayMs?: number;
}

function ProvenancePill({ kind, onClick }: { kind: ProvenanceBadge; onClick: () => void }) {
  const cls =
    kind === "SIMULATED"
      ? "badge badge-simulated"
      : kind === "MANAGER"
        ? "badge badge-manager"
        : kind === "MODEL"
          ? "badge badge-model"
          : "badge badge-data";
  return (
    <button type="button" className={cls} onClick={onClick}>
      {kind}
    </button>
  );
}

export function CreatorCard({
  item,
  rank,
  sharedScaleMax,
  isReceiptOpen,
  onToggleReceipt,
  onOpenLedger,
  animationDelayMs = 0,
}: CreatorCardProps) {
  const theme = SPINE_THEMES[(rank - 1) % SPINE_THEMES.length];
  const digits = item.creator_code.replace(/\D/g, "");
  const mult = item.posts >= 2 ? 1.8 : 1.0;
  const low = item.p10_views * mult;
  const high = item.p90_views * mult;
  const leftPct = Math.max(0, Math.min(94, (low / sharedScaleMax) * 100));
  const widthPct = Math.max(8, Math.min(100 - leftPct, ((high - low) / sharedScaleMax) * 100));
  const dotVal = item.usual_views ?? item.recent_median_views;
  const dotPct = Math.max(4, Math.min(96, (dotVal / sharedScaleMax) * 100));
  const mom = item.momentum;
  const growthPct =
    item.growth_4w !== null && item.growth_4w !== undefined ? item.growth_4w * 100 : null;
  const vpr = Math.round(item.views_per_1k_inr ?? 0).toLocaleString("en-IN");

  function handlePointerMove(e: PointerEvent<HTMLElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * 100;
    const py = ((e.clientY - rect.top) / rect.height) * 100;
    e.currentTarget.style.setProperty("--mx", `${px}%`);
    e.currentTarget.style.setProperty("--my", `${py}%`);
    const rx = ((py - 50) / 50) * -4.5;
    const ry = ((px - 50) / 50) * 5.5;
    e.currentTarget.style.setProperty("--rx", `${rx.toFixed(2)}deg`);
    e.currentTarget.style.setProperty("--ry", `${ry.toFixed(2)}deg`);
  }

  function handlePointerLeave(e: PointerEvent<HTMLElement>) {
    e.currentTarget.style.setProperty("--mx", "50%");
    e.currentTarget.style.setProperty("--my", "22%");
    e.currentTarget.style.setProperty("--rx", "0deg");
    e.currentTarget.style.setProperty("--ry", "0deg");
  }

  const spineLabel =
    item.format && item.format !== "Mixed format"
      ? item.format.toUpperCase()
      : (item.topic || "CREATOR").toUpperCase();

  return (
    <article
      className="collector-card"
      style={
        {
          "--card-accent": theme.accent,
          "--card-glow": theme.glow,
          animationDelay: `${animationDelayMs}ms`,
        } as React.CSSProperties
      }
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
    >
      {/* Holographic hover-to-shine foil sweep */}
      <div className="collector-shine" aria-hidden="true" />

      {/* Right-edge Spotify-Wrapped style vertical spine ribbon */}
      <div className="collector-spine" style={{ background: theme.spine }} aria-hidden="true">
        <span className="spine-brand">✦ NORTHSTAR</span>
        <span className="spine-mid">{spineLabel}</span>
        <span className="spine-rank">#{String(rank).padStart(2, "0")}</span>
      </div>

      {/* Main obsidian card body */}
      <div className="collector-body">
        {/* Top floating rank / rising pill */}
        <div className="collector-top-badges">
          <span className="orb-mini" style={{ background: theme.orb }}>
            {item.is_rising_standout ? "↗" : rank}
          </span>
          {item.is_rising_standout ? (
            <span className="collector-rising-chip">↗ Rising gem</span>
          ) : (
            <span className="collector-tier-chip">{item.tier}</span>
          )}
        </div>

        {/* Circular glowing creator portrait orb */}
        <div className="collector-portrait-wrap">
          <div className="collector-portrait-ring" style={{ background: theme.orb }}>
            <div className="collector-portrait-inner">
              <span className="portrait-code">{digits}</span>
              <span className="portrait-niche">{item.topic}</span>
            </div>
          </div>
        </div>

        {/* Bold creator code title */}
        <div className="collector-title-block">
          <h3 className="collector-name" style={{ color: theme.accent }}>
            {item.creator_code}
          </h3>
          <div className="collector-fee">
            {formatInr(item.spend_inr)}{" "}
            <span>
              · {item.posts} post{item.posts === 1 ? "" : "s"} · SIMULATED
            </span>
          </div>
        </div>

        {/* Signature 2-column Spotify-Wrapped stat row */}
        <div className="collector-stats-pair">
          <div>
            <div className="cstat-lbl">TYPICAL VIEWS</div>
            <div className="cstat-val">{formatCompact(dotVal)}</div>
          </div>
          <div className="cstat-divider" />
          <div>
            <div className="cstat-lbl">MOMENTUM</div>
            <div
              className={`cstat-val ${
                mom !== null && mom !== undefined
                  ? mom >= 1.1
                    ? "cstat-up"
                    : mom < 0.85
                      ? "cstat-down"
                      : ""
                  : ""
              }`}
            >
              {mom !== null && mom !== undefined ? `${mom.toFixed(2)}×` : "Steady"}
            </div>
          </div>
        </div>

        {/* Neon 8-in-10 shared-scale range bar */}
        <div className="collector-range">
          <div className="collector-range-labels">
            <span>8 in 10 range</span>
            <strong>
              {formatCompact(low)} – {formatCompact(high)}
            </strong>
          </div>
          <div className="collector-range-track">
            <div
              className="collector-range-fill"
              style={{
                left: `${leftPct}%`,
                width: `${widthPct}%`,
                background: theme.spine,
              }}
            />
            <div
              className="collector-range-dot"
              style={{ left: `${dotPct}%` }}
              title={`Typical post: ${formatCompact(dotVal)} views`}
            />
          </div>
        </div>

        {/* Compact insight row */}
        <div className="collector-meta-line">
          <span>~{vpr} views/₹1k</span>
          {growthPct !== null && Math.abs(growthPct) >= 0.5 && (
            <span>
              {growthPct >= 0 ? "+" : ""}
              {growthPct.toFixed(1)}% / 4w
            </span>
          )}
          <span>{(item.engagement_rate * 100).toFixed(1)}% likes</span>
        </div>

        {/* Footer clean badge & receipt toggle */}
        <div className="collector-footer">
          <span className="collector-clean-pill">✓ Clean pick</span>
          <button type="button" className="collector-story-btn" onClick={onToggleReceipt}>
            {isReceiptOpen ? "Hide ▴" : "Receipt ▾"}
          </button>
        </div>

        {isReceiptOpen && (
          <div className="collector-receipt">
            <div>{item.reasoning_story}</div>
            <div className="receipt-chips">
              <ProvenancePill
                kind={item.views_label}
                onClick={() => onOpenLedger("expected_views")}
              />
              <ProvenancePill
                kind={item.price_label}
                onClick={() => onOpenLedger("total_spend")}
              />
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
