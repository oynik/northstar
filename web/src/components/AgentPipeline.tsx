"use client";

interface AgentPipelineProps {
  /** True while actively sweeping signals across the conduit. */
  running: boolean;
  /** Number of cards currently revealed below (0..4) — drives exact per-card sync! */
  revealedCount: number;
  /** 0 = idle/done, 1 = agents active, 2 = optimiser, 3 = cards syncing */
  phase: number;
  /** Number of flagged creators held out by Campaign Auditor. */
  heldOutCount?: number;
  /** Optional replay trigger. */
  onReplay?: () => void;
}

const AGENTS = [
  { name: "Trend Scout", sub: "Topic momentum" },
  { name: "Influencer Intel", sub: "LightGBM P10–P90" },
  { name: "Campaign Auditor", sub: "Clean-first check" },
];

// Ultra-clean 1.25px geometric curves connecting 3 agents (y=0) -> junction (500,32) -> 4 card tops (y=68)
const TOP_PATHS = [
  "M166,0 C166,22 360,22 500,32",
  "M500,0 L500,32",
  "M834,0 C834,22 640,22 500,32",
];

// Aligned precisely to the horizontal centers of a 4-column equal grid: 12.5%, 37.5%, 62.5%, 87.5%
const CARD_PORTS = [
  { idx: 0, x: 125, d: "M500,32 C340,32 125,36 125,68" },
  { idx: 1, x: 375, d: "M500,32 C445,32 375,38 375,68" },
  { idx: 2, x: 625, d: "M500,32 C555,32 625,38 625,68" },
  { idx: 3, x: 875, d: "M500,32 C660,32 875,36 875,68" },
];

export function AgentPipeline({
  running,
  revealedCount,
  phase,
  heldOutCount = 0,
  onReplay,
}: AgentPipelineProps) {
  const agentsDone = !running || phase >= 2;
  const hubLit = running ? phase >= 2 : true;

  return (
    <div className={`conduit-shell ${running ? "is-running" : "is-settled"}`} aria-label="Agent pipeline">
      {/* Row 1: 3 minimal architectural agent pills */}
      <div className="conduit-agents">
        {AGENTS.map((agent, idx) => {
          const isActive = running && phase === 1;
          const isDone = agentsDone;
          return (
            <div
              key={agent.name}
              className={`conduit-pill ${isActive ? "is-active" : ""} ${isDone ? "is-done" : ""}`}
              style={{ transitionDelay: running ? `${idx * 90}ms` : "0ms" }}
            >
              <span className="conduit-dot" aria-hidden="true" />
              <span className="conduit-name">{agent.name}</span>
              <span className="conduit-sub">{agent.sub}</span>
            </div>
          );
        })}
      </div>

      {/* Row 2: Hairline precision SVG conduit aligned straight to the 4 card slots below */}
      <svg
        className="conduit-svg"
        viewBox="0 0 1000 68"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="conduitActiveGrad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#0891b2" stopOpacity="0.85" />
            <stop offset="50%" stopColor="#4f46e5" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#059669" stopOpacity="0.85" />
          </linearGradient>
        </defs>

        {/* Quiet permanent hairline rails */}
        {TOP_PATHS.map((d, i) => (
          <path
            key={`tb-${i}`}
            d={d}
            stroke="rgba(15, 23, 42, 0.11)"
            strokeWidth="1.25"
            fill="none"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {CARD_PORTS.map((port) => (
          <path
            key={`lb-${port.idx}`}
            d={port.d}
            stroke="rgba(15, 23, 42, 0.11)"
            strokeWidth="1.25"
            fill="none"
            vectorEffect="non-scaling-stroke"
          />
        ))}

        {/* Smooth single-pass light draw on upper traces */}
        {(running || !running) &&
          TOP_PATHS.map((d, i) => (
            <path
              key={`ta-${i}`}
              d={d}
              pathLength="100"
              stroke="url(#conduitActiveGrad)"
              strokeWidth="1.5"
              strokeLinecap="round"
              fill="none"
              vectorEffect="non-scaling-stroke"
              className={running ? "conduit-trace-top" : "conduit-trace-settled"}
              style={{ animationDelay: `${i * 70}ms` }}
            />
          ))}

        {/* Lower traces fire in exact lockstep with each card revealing below */}
        {CARD_PORTS.map((port) => {
          const lit = !running || revealedCount > port.idx || phase >= 3;
          return (
            <path
              key={`la-${port.idx}`}
              d={port.d}
              pathLength="100"
              stroke="url(#conduitActiveGrad)"
              strokeWidth="1.5"
              strokeLinecap="round"
              fill="none"
              vectorEffect="non-scaling-stroke"
              className={
                running
                  ? lit
                    ? "conduit-trace-port"
                    : "conduit-trace-idle"
                  : "conduit-trace-settled"
              }
              style={{ animationDelay: `${port.idx * 90}ms` }}
            />
          );
        })}

        {/* Tiny minimal junction node (no bulky box) */}
        <circle
          cx="500"
          cy="32"
          r="4.5"
          fill={hubLit ? "#4f46e5" : "#cbd5e1"}
          stroke="#ffffff"
          strokeWidth="2"
          vectorEffect="non-scaling-stroke"
          style={{ transition: "fill 0.35s ease" }}
        />

        {/* Quiet hairline landing ticks directly over the 4 cards */}
        {CARD_PORTS.map((port) => {
          const lit = !running || revealedCount > port.idx;
          return (
            <circle
              key={`dot-${port.idx}`}
              cx={port.x}
              cy="65.5"
              r="2.8"
              fill={lit ? "#0f172a" : "#cbd5e1"}
              vectorEffect="non-scaling-stroke"
              style={{ transition: "fill 0.32s ease" }}
            />
          );
        })}
      </svg>

      {/* Subtle status footer line integrated cleanly */}
      <div className="conduit-meta">
        <span>
          {running
            ? phase >= 3
              ? "Ranking & revealing verified picks…"
              : phase >= 2
                ? "Optimising budget under safety caps…"
                : "Running Trend Scout, Intel & Auditor…"
            : `All 3 agents converged${heldOutCount > 0 ? ` · ${heldOutCount} flagged held out` : ""}`}
        </span>
        {!running && onReplay && (
          <button type="button" className="conduit-replay-btn" onClick={onReplay}>
            Replay trace
          </button>
        )}
      </div>
    </div>
  );
}
