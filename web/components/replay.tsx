"use client";
import { useState } from "react";
import { Check, RotateCcw } from "lucide-react";

// Minutes after 14:00 on the chart's time axis; the playhead passes each beat at its minute.
const span = 11;
const width = 480;
const x = (minute: number) => (minute / span) * width;
const errors: [number, number][] = [
  [0, 118],
  [0.7, 116],
  [1.3, 119],
  [1.8, 112],
  [2.1, 70],
  [2.5, 34],
  [3.1, 27],
  [3.8, 35],
  [4.6, 24],
  [5.4, 32],
  [6.2, 23],
  [7, 31],
  [7.6, 25],
  [8, 30],
  [8.5, 72],
  [9.1, 108],
  [9.8, 117],
  [11, 118],
];
const line = errors.map(([m, y]) => `${x(m).toFixed(1)} ${y}`).join("L");
const beats = [
  [2, "Alert", "Checkout errors jump from 0.2% to 7.9%."],
  [
    2.6,
    "Evidence",
    "20 of 20 database connections in use, after a 13:58 deploy moved the nightly export into the API.",
  ],
  [3.2, "Likely cause", "Database pool exhaustion, with three sources cited."],
  [5, "Asha approves a fix", "Stop the work that is holding connections."],
  [8, "Asha stops the export", "Errors fall back to normal."],
] as const;
const clock = (minute: number) =>
  `14:${String(Math.floor(minute)).padStart(2, "0")}`;

// One incident from start to finish. Styles play it; without motion it shows the end state.
export function Replay() {
  const [run, setRun] = useState(0);
  return (
    <figure className="replay" key={run}>
      <figcaption>
        <span>Example incident, 11 minutes</span>
        <button type="button" onClick={() => setRun(run + 1)}>
          <RotateCcw size={13} aria-hidden="true" /> Replay
        </button>
      </figcaption>
      <svg
        viewBox={`0 0 ${width} 150`}
        role="img"
        aria-label="Checkout error rate: it jumps at 14:02 and returns to normal after 14:08"
      >
        <g className="replaygrid" aria-hidden="true">
          {[24, 71, 118].map((y) => (
            <path key={y} d={`M0 ${y}H${width}`} />
          ))}
          {[0, 2, 5, 8, 11].map((m) => (
            <text
              key={m}
              x={x(m)}
              y={144}
              textAnchor={m === 0 ? "start" : m === span ? "end" : "middle"}
            >
              {clock(m)}
            </text>
          ))}
        </g>
        <g className="replaydata" aria-hidden="true">
          <path className="area" d={`M${line}L${width} 126L0 126Z`} />
          <path className="line" d={`M${line}`} />
        </g>
        <path className="playhead" d="M0 8V126" aria-hidden="true" />
        {([2, 5, 8] as const).map((m) => (
          <circle
            key={m}
            className="beatdot"
            style={{ "--at": m / span } as React.CSSProperties}
            cx={x(m)}
            cy={m === 2 ? 82 : m === 5 ? 28 : 30}
            r={5}
            aria-hidden="true"
          />
        ))}
      </svg>
      <ol>
        {beats.map(([minute, title, text], index) => (
          <li
            key={title}
            className={index === 3 ? "human" : ""}
            style={{ "--at": minute / span } as React.CSSProperties}
          >
            <time>{clock(minute)}</time>
            <div>
              <b>
                {title}
                {index === 3 && <Check size={14} strokeWidth={3} />}
              </b>
              {text}
            </div>
          </li>
        ))}
      </ol>
    </figure>
  );
}
