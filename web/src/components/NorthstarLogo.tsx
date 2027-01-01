"use client";

import { useId } from "react";

interface NorthstarLogoProps {
  /** Whether Northstar is actively thinking, building a plan, or speaking. */
  active?: boolean;
  /** Render the wordmark beside the emblem. */
  showWordmark?: boolean;
  /** Size preset. */
  size?: "xs" | "sm" | "md" | "lg";
  className?: string;
}

const HEIGHT_BY_SIZE: Record<NonNullable<NorthstarLogoProps["size"]>, number> = {
  xs: 20,
  sm: 28,
  md: 42,
  lg: 60,
};

// Exact beveled geometric "N" matching web/public/northstar-logo.png
const N_FILL_PATH =
  "M16,24 L27.5,24 L68.5,60.5 L68.5,47 L79.5,47 L79.5,76 L68,76 L27.5,40.5 L27.5,66.5 L16,78 Z";

// Continuous centerline trace for the glowing light sweep along the "N"
const N_TRACE_PATH = "M21.8,74 L21.8,26 L74,73 L74,47";

// Slender four-pointed celestial compass star perched on the right stem
const STAR_PATH = "M74,2 Q76.2,25.2 102,29 Q76.2,32.8 74,56 Q71.8,32.8 46,29 Q71.8,25.2 74,2 Z";

export function NorthstarLogo({
  active = false,
  showWordmark = false,
  size = "sm",
  className = "",
}: NorthstarLogoProps) {
  const uid = useId().replace(/:/g, "");
  const gradN = `ns-n-grad-${uid}`;
  const gradStar = `ns-star-grad-${uid}`;
  const gradTrace = `ns-trace-grad-${uid}`;
  const h = HEIGHT_BY_SIZE[size];
  const w = Math.round(h * (110 / 84));

  return (
    <span
      className={`ns-logo-wrap ${active ? "ns-logo-active" : "ns-logo-idle"} ${className}`}
      aria-hidden={!showWordmark}
    >
      <svg
        width={w}
        height={h}
        viewBox="0 0 110 84"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="ns-logo-svg"
        role="img"
        aria-label="Northstar"
      >
        <defs>
          <linearGradient id={gradN} x1="12" y1="22" x2="84" y2="78" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={active ? "#0ea5e9" : "#06163a"} />
            <stop offset="52%" stopColor={active ? "#4f46e5" : "#0b2250"} />
            <stop offset="100%" stopColor={active ? "#7c3aed" : "#06163a"} />
          </linearGradient>
          <linearGradient id={gradStar} x1="46" y1="2" x2="102" y2="56" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={active ? "#22d3ee" : "#06163a"} />
            <stop offset="50%" stopColor={active ? "#818cf8" : "#0b2250"} />
            <stop offset="100%" stopColor={active ? "#c084fc" : "#06163a"} />
          </linearGradient>
          <linearGradient id={gradTrace} x1="16" y1="78" x2="80" y2="24" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#22d3ee" />
            <stop offset="50%" stopColor="#a5b4fc" />
            <stop offset="100%" stopColor="#f0abfc" />
          </linearGradient>
        </defs>

        {/* Soft expanding celestial halo ring when AI is thinking/speaking */}
        {active && (
          <circle
            cx="74"
            cy="29"
            r="14"
            className="ns-star-halo"
            stroke={`url(#${gradTrace})`}
            strokeWidth="1.8"
            fill="none"
          />
        )}
        {active && (
          <circle
            cx="74"
            cy="29"
            r="14"
            className="ns-star-halo ns-star-halo-delay"
            stroke="#22d3ee"
            strokeWidth="1.2"
            fill="none"
          />
        )}

        {/* Primary beveled "N" glyph */}
        <path d={N_FILL_PATH} fill={`url(#${gradN})`} className="ns-n-body" />

        {/* Flowing aurora energy trace along the "N" when active */}
        {active && (
          <path
            d={N_TRACE_PATH}
            stroke={`url(#${gradTrace})`}
            strokeWidth="3.6"
            strokeLinecap="round"
            strokeLinejoin="round"
            fill="none"
            pathLength="100"
            className="ns-n-trace"
          />
        )}

        {/* Signature 4-pointed celestial Northstar */}
        <path d={STAR_PATH} fill={`url(#${gradStar})`} className="ns-star" />

        {/* Crisp inner star core glint */}
        <circle
          cx="74"
          cy="29"
          r={active ? 3.2 : 1.8}
          fill="#ffffff"
          className="ns-star-core"
        />
      </svg>

      {showWordmark && (
        <span className={`ns-wordmark ${size === "sm" ? "ns-wordmark-sm" : ""}`}>
          NORTHSTAR
        </span>
      )}
    </span>
  );
}
