"use client";

import { NorthstarLogo } from "@/components/NorthstarLogo";

interface AgentPipelineProps {
  /** 0 = agents ignite, 1 = upper nerves flow, 2 = optimiser arbitrates, 3 = lower nerves reveal cards */
  step: number;
}

const AGENTS = [
  {
    id: "trend",
    name: "Trend Scout",
    sub: "Weekly topic momentum",
    metric: "Rolling-origin share",
    color: "#22d3ee",
    cx: 170,
    tag: "AGENT 01",
  },
  {
    id: "intel",
    name: "Influencer Intel",
    sub: "LightGBM P10–P90 forecasts",
    metric: "4 quantile models",
    color: "#818cf8",
    cx: 500,
    tag: "AGENT 02",
  },
  {
    id: "auditor",
    name: "Campaign Auditor",
    sub: "Clean-first integrity check",
    metric: "Robust log-scale audit",
    color: "#34d399",
    cx: 830,
    tag: "AGENT 03",
  },
];

// Cubic-bezier nerve paths from each agent (y=96) down to central Optimiser hub (500, 178)
const UPPER_NERVES = [
  { id: "u1a", d: "M170,96 C170,152 340,142 500,178", color: "#22d3ee", delay: "0s" },
  { id: "u1b", d: "M154,96 C140,165 320,160 500,178", color: "#06b6d4", delay: "0.28s", thin: true },
  { id: "u2a", d: "M500,96 C500,128 500,148 500,178", color: "#818cf8", delay: "0.14s" },
  { id: "u2b", d: "M486,96 C472,130 482,152 500,178", color: "#c084fc", delay: "0.42s", thin: true },
  { id: "u2c", d: "M514,96 C528,130 518,152 500,178", color: "#6366f1", delay: "0.55s", thin: true },
  { id: "u3a", d: "M830,96 C830,152 660,142 500,178", color: "#34d399", delay: "0.22s" },
  { id: "u3b", d: "M846,96 C860,165 680,160 500,178", color: "#10b981", delay: "0.48s", thin: true },
];

// Fan-out nerve paths from central Optimiser hub (500, 212) into the 4 creator card slots
const LOWER_NERVES = [
  { id: "l1", d: "M500,212 C420,256 165,228 125,296", color: "#22d3ee", delay: "0.1s" },
  { id: "l1b", d: "M492,212 C390,262 195,244 138,296", color: "#6366f1", delay: "0.45s", thin: true },
  { id: "l2", d: "M500,212 C455,252 395,242 375,296", color: "#818cf8", delay: "0.2s" },
  { id: "l2b", d: "M504,212 C465,258 410,250 385,296", color: "#c084fc", delay: "0.5s", thin: true },
  { id: "l3", d: "M500,212 C545,252 605,242 625,296", color: "#a855f7", delay: "0.28s" },
  { id: "l3b", d: "M496,212 C535,258 590,250 615,296", color: "#22d3ee", delay: "0.58s", thin: true },
  { id: "l4", d: "M500,212 C580,256 835,228 875,296", color: "#34d399", delay: "0.35s" },
  { id: "l4b", d: "M508,212 C610,262 805,244 862,296", color: "#06b6d4", delay: "0.65s", thin: true },
];

export function AgentPipeline({ step }: AgentPipelineProps) {
  const upperActive = step >= 0;
  const hubActive = step >= 1;
  const lowerActive = step >= 2;

  return (
    <section className="pipeline-dark-stage" aria-live="polite" aria-label="Three-agent pipeline">
      <div className="pipeline-dark-head">
        <div className="pipeline-brand-row">
          <NorthstarLogo size="sm" active />
          <div>
            <div className="pipeline-dark-title">
              Three specialist agents evaluating your campaign
            </div>
            <div className="pipeline-dark-sub">
              Real YouNiverse history · LightGBM quantiles · PuLP integer optimisation
            </div>
          </div>
        </div>
        <span className="pipeline-status-chip">
          <span className="pipeline-spark" aria-hidden="true" />
          {step >= 3
            ? "Revealing verified picks…"
            : step >= 2
              ? "Optimising budget & fan-out"
              : step >= 1
                ? "Arbitrating agent signals"
                : "Scanning creator pool"}
        </span>
      </div>

      {/* Neural Wire SVG Stage */}
      <div className="neural-canvas-wrap">
        <svg
          className="neural-svg"
          viewBox="0 0 1000 302"
          preserveAspectRatio="xMidYMid meet"
          aria-hidden="true"
        >
          <defs>
            <filter id="nsGlow" x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="4" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
            <filter id="nsSoftGlow" x="-50%" y="-50%" width="200%" height="200%">
              <feGaussianBlur stdDeviation="9" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
            <linearGradient id="hubGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#06b6d4" />
              <stop offset="50%" stopColor="#6366f1" />
              <stop offset="100%" stopColor="#c084fc" />
            </linearGradient>
          </defs>

          {/* Background faint grid rails */}
          {UPPER_NERVES.map((n) => (
            <path
              key={`bg-${n.id}`}
              d={n.d}
              stroke="rgba(148,163,184,0.14)"
              strokeWidth={n.thin ? 1 : 2}
              fill="none"
            />
          ))}
          {LOWER_NERVES.map((n) => (
            <path
              key={`bg-${n.id}`}
              d={n.d}
              stroke="rgba(148,163,184,0.12)"
              strokeWidth={n.thin ? 1 : 2}
              fill="none"
            />
          ))}

          {/* Active glowing upper nerve wires (3 agents -> Optimiser) */}
          {UPPER_NERVES.map((n) => (
            <g key={n.id} filter="url(#nsGlow)">
              <path
                d={n.d}
                pathLength="100"
                stroke={n.color}
                strokeWidth={n.thin ? 1.5 : 2.8}
                strokeOpacity={n.thin ? 0.5 : 0.85}
                fill="none"
                className={upperActive ? "nerve-draw" : ""}
                style={{ animationDelay: n.delay }}
              />
              {upperActive && (
                <path
                  d={n.d}
                  pathLength="100"
                  stroke="#ffffff"
                  strokeWidth={n.thin ? 1.6 : 2.6}
                  strokeLinecap="round"
                  fill="none"
                  className="nerve-pulse"
                  style={{ animationDelay: n.delay }}
                />
              )}
            </g>
          ))}

          {/* Active glowing lower nerve wires (Optimiser -> 4 Creator Cards) */}
          {LOWER_NERVES.map((n) => (
            <g key={n.id} filter="url(#nsGlow)">
              <path
                d={n.d}
                pathLength="100"
                stroke={n.color}
                strokeWidth={n.thin ? 1.5 : 2.8}
                strokeOpacity={n.thin ? 0.45 : 0.88}
                fill="none"
                className={lowerActive ? "nerve-draw" : ""}
                style={{ animationDelay: n.delay, opacity: lowerActive ? undefined : 0 }}
              />
              {lowerActive && (
                <path
                  d={n.d}
                  pathLength="100"
                  stroke="#ffffff"
                  strokeWidth={n.thin ? 1.4 : 2.6}
                  strokeLinecap="round"
                  fill="none"
                  className="nerve-pulse"
                  style={{ animationDelay: n.delay }}
                />
              )}
            </g>
          ))}

          {/* Central Arbitration & PuLP Optimiser Hub */}
          <g className={hubActive ? "hub-lit" : ""}>
            <circle
              cx="500"
              cy="194"
              r="34"
              fill="rgba(99,102,241,0.14)"
              stroke="url(#hubGrad)"
              strokeWidth="1.5"
              className="hub-ring-outer"
            />
            <rect
              x="398"
              y="168"
              width="204"
              height="52"
              rx="26"
              fill="#0c1228"
              stroke="url(#hubGrad)"
              strokeWidth={hubActive ? 2.4 : 1.4}
              filter={hubActive ? "url(#nsSoftGlow)" : undefined}
            />
            <text
              x="500"
              y="191"
              textAnchor="middle"
              fill="#ffffff"
              fontSize="12.5"
              fontWeight="800"
              letterSpacing="0.06em"
            >
              ARBITRATION + PuLP
            </text>
            <text
              x="500"
              y="207"
              textAnchor="middle"
              fill="#67e8f9"
              fontSize="9.8"
              fontWeight="600"
              letterSpacing="0.04em"
            >
              CLEAN-FIRST OPTIMISER
            </text>
          </g>

          {/* 4 glowing terminal sockets directly over the 4 creator card slots */}
          {[125, 375, 625, 875].map((cx, i) => (
            <g key={cx}>
              <circle
                cx={cx}
                cy="296"
                r={lowerActive ? 7 : 4}
                fill={lowerActive ? "#22d3ee" : "rgba(148,163,184,0.3)"}
                filter={lowerActive ? "url(#nsGlow)" : undefined}
                className={lowerActive ? "socket-pulse" : ""}
                style={{ animationDelay: `${i * 0.14}s` }}
              />
              {lowerActive && (
                <circle
                  cx={cx}
                  cy="296"
                  r="14"
                  fill="none"
                  stroke="#67e8f9"
                  strokeWidth="1.2"
                  className="socket-ring"
                  style={{ animationDelay: `${i * 0.18}s` }}
                />
              )}
            </g>
          ))}
        </svg>

        {/* Crisp HTML Agent Pills aligned directly above the 3 wire origins */}
        <div className="neural-agent-row">
          {AGENTS.map((agent, idx) => {
            const done = step >= idx + 1 || step >= 3;
            const active = step === idx || (step >= 1 && !done);
            return (
              <div
                key={agent.id}
                className={`agent-node-pill ${active ? "is-active" : ""} ${done ? "is-done" : ""}`}
                style={{ "--agent-color": agent.color } as React.CSSProperties}
              >
                <div className="agent-node-top">
                  <span className="agent-node-tag">{agent.tag}</span>
                  <span className="agent-node-dot">{done ? "✓" : ""}</span>
                </div>
                <div className="agent-node-name">{agent.name}</div>
                <div className="agent-node-sub">{agent.sub}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 4 Iridescent Dark Collector Card Shimmer Silhouettes */}
      <div className="shimmer-dark-grid" aria-hidden="true">
        {[0, 1, 2, 3].map((idx) => (
          <div
            key={idx}
            className={`shimmer-dark-card ${lowerActive ? "is-wired" : ""}`}
            style={{ animationDelay: `${idx * 170}ms` }}
          >
            <div className="shimmer-spine" />
            <div className="shimmer-orb" />
            <div className="shimmer-dbar" style={{ height: 22, width: "54%", marginTop: 12 }} />
            <div className="shimmer-dbar" style={{ height: 12, width: "70%" }} />
            <div className="shimmer-dbar" style={{ height: 52, width: "86%", marginTop: "auto" }} />
            <div className="shimmer-dbar" style={{ height: 10, width: "82%" }} />
          </div>
        ))}
      </div>
    </section>
  );
}
