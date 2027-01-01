"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { dateTime, time } from "@/lib/format";
import type { Point } from "@/lib/model";

type Props = {
  points: Point[];
  value?: "temperature" | "humidity";
  low?: number;
  high?: number | null;
  height?: number;
  /** Leave out the time axis and the tooltip, for a strip in a list. */
  compact?: boolean;
  label: string;
};

const MAX_GAP = 20 * 60_000; // the pen lifts when a device is silent for longer

function niceStep(span: number, count: number): number {
  const raw = span / count;
  const base = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * base).find((step) => step >= raw) ?? raw;
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Recorder paper: the safe band is printed on it, and the pen writes red outside that band. */
export function StripChart({ points, value = "temperature", low, high, height = 320, compact, label }: Props) {
  const [box, width] = useWidth();
  const [over, setOver] = useState<number>();
  const clip = useId();
  const unit = value === "temperature" ? "°C" : "%";
  const left = compact ? 0 : 44;
  const bottom = compact ? 0 : 28;
  const top = 8;

  const drawn = useMemo(() => {
    const rows = points
      .map((p) => ({ at: +new Date(p.ts), ...(value === "temperature" ? p : { avg: p.humidity, min: p.humidity, max: p.humidity }) }))
      .filter((p): p is typeof p & { avg: number; min: number; max: number } => p.avg != null);
    if (!rows.length || !width) return null;
    const values = [...rows.flatMap((r) => [r.min, r.max]), ...[low, high].filter((v) => v != null)];
    let [floor, ceiling] = [Math.min(...values), Math.max(...values)];
    const pad = Math.max((ceiling - floor) * 0.12, 0.5);
    [floor, ceiling] = [floor - pad, ceiling + pad];
    const [from, to] = [rows[0]!.at, Math.max(rows.at(-1)!.at, rows[0]!.at + 60_000)];
    const x = (at: number) => left + ((at - from) / (to - from)) * (width - left - 2);
    const y = (v: number) => top + (1 - (v - floor) / (ceiling - floor)) * (height - top - bottom);

    const gaps: [number, number][] = [];
    let line = "";
    rows.forEach((row, i) => {
      const before = rows[i - 1];
      const lifted = !before || row.at - before.at > MAX_GAP;
      if (before && lifted) gaps.push([x(before.at), x(row.at)]);
      line += `${lifted ? "M" : "L"}${x(row.at).toFixed(1)} ${y(row.avg).toFixed(1)}`;
      // A bucket that holds several readings shows its full spread, so no short peak is lost.
      if (row.max - row.min > 0.05) {
        line += `V${y(row.max).toFixed(1)}V${y(row.min).toFixed(1)}V${y(row.avg).toFixed(1)}`;
      }
    });

    const step = niceStep(ceiling - floor, compact ? 4 : 6);
    const levels: number[] = [];
    for (let v = Math.ceil(floor / step) * step; v <= ceiling; v += step) levels.push(+v.toFixed(6));
    const hours = [0.25, 0.5, 1, 2, 3, 6, 12, 24, 48].find((h) => (to - from) / (h * 3600_000) <= width / 90) ?? 96;
    const tick = hours * 3600_000;
    const offset = new Date(from).getTimezoneOffset() * 60_000;
    const times: number[] = [];
    for (let t = Math.ceil((from - offset) / tick) * tick + offset; t <= to; t += tick) times.push(t);
    return { rows, x, y, line, gaps, levels, times, tick };
  }, [points, value, low, high, width, height, left, bottom, compact]);

  const [limitTop, limitBottom] = drawn
    ? [high == null ? 0 : drawn.y(high), low == null ? height - bottom : drawn.y(low)]
    : [0, 0];
  const active = over === undefined ? undefined : drawn?.rows[over];

  return (
    <div ref={box} className="relative" style={{ height }}>
      {drawn && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={label}
          className="block touch-pan-y"
          onPointerLeave={() => setOver(undefined)}
          onPointerMove={(event) => {
            if (compact) return;
            const at = event.clientX - event.currentTarget.getBoundingClientRect().left;
            let best = 0;
            drawn.rows.forEach((row, i) => {
              if (Math.abs(drawn.x(row.at) - at) < Math.abs(drawn.x(drawn.rows[best]!.at) - at)) best = i;
            });
            setOver(best);
          }}
        >
          <clipPath id={`${clip}-in`}>
            <rect x="0" y={limitTop} width={width} height={Math.max(0, limitBottom - limitTop)} />
          </clipPath>
          <clipPath id={`${clip}-out`}>
            <rect x="0" y="0" width={width} height={limitTop} />
            <rect x="0" y={limitBottom} width={width} height={Math.max(0, height - limitBottom)} />
          </clipPath>
          {(low != null || high != null) && (
            <rect x={left} y={limitTop} width={width - left} height={Math.max(0, limitBottom - limitTop)} fill="#d5ecdf" />
          )}
          {drawn.times.map((t) => (
            <line key={t} x1={drawn.x(t)} x2={drawn.x(t)} y1={0} y2={height - bottom} stroke="#10283a14" />
          ))}
          {drawn.levels.map((v) => (
            <g key={v}>
              <line x1={left} x2={width} y1={drawn.y(v)} y2={drawn.y(v)} stroke="#10283a14" />
              {!compact && (
                <text x={left - 8} y={drawn.y(v) + 4} textAnchor="end" fontSize="13" fill="#4c6475">
                  {String(v).replace("-", "−")}
                </text>
              )}
            </g>
          ))}
          {drawn.gaps.map(([a, b]) => (
            <g key={a}>
              <rect x={a} y={0} width={b - a} height={height - bottom} fill="#4c647522" />
              {b - a > 70 && (
                <text x={(a + b) / 2} y={18} textAnchor="middle" fontSize="13" fill="#4c6475">
                  No signal
                </text>
              )}
            </g>
          ))}
          {!compact &&
            [low, high].map(
              (limit, i) =>
                limit != null && (
                  <g key={i}>
                    <line x1={left} x2={width} y1={drawn.y(limit)} y2={drawn.y(limit)} stroke="#4c6475" strokeWidth="1.5" strokeDasharray="6 4" />
                    <text x={left + 8} y={drawn.y(limit) + (i ? -6 : 16)} fontSize="13" fill="#10283a">
                      {i ? "Upper" : "Lower"} limit {String(limit).replace("-", "−")} {unit}
                    </text>
                  </g>
                ),
            )}
          {[
            ["in", "#0e3a53"],
            ["out", "#c21f36"],
          ].map(([side, color]) => (
            <path
              key={side}
              d={drawn.line}
              clipPath={`url(#${clip}-${side})`}
              fill="none"
              stroke={color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
          {drawn.times.map(
            (t) =>
              !compact &&
              drawn.x(t) < width - 24 && (
                <text key={t} x={drawn.x(t)} y={height - 8} textAnchor="middle" fontSize="13" fill="#4c6475">
                  {drawn.tick >= 86400_000 || new Date(t).getHours() + new Date(t).getMinutes() === 0
                    ? new Date(t).toLocaleDateString("en", { day: "numeric", month: "short" })
                    : time(t)}
                </text>
              ),
          )}
          {active && (
            <g>
              <line x1={drawn.x(active.at)} x2={drawn.x(active.at)} y1={0} y2={height - bottom} stroke="#10283a" />
              <circle cx={drawn.x(active.at)} cy={drawn.y(active.avg)} r="5" fill="#10283a" stroke="#f7fbfc" strokeWidth="2" />
            </g>
          )}
        </svg>
      )}
      {active && drawn && (
        <p
          className="pointer-events-none absolute top-2 z-10 -translate-x-1/2 whitespace-nowrap bg-ink px-3 py-1.5 leading-snug text-white"
          style={{ left: Math.min(width - 90, Math.max(left + 80, drawn.x(active.at))) }}
        >
          <strong>
            {active.avg.toFixed(1).replace("-", "−")} {unit}
          </strong>{" "}
          {active.max - active.min > 0.05 && `(${active.min} to ${active.max}) `}
          {dateTime(new Date(active.at).toISOString())}
        </p>
      )}
      {points.length === 0 && <p className="grid h-full place-items-center text-soft">No readings yet</p>}
    </div>
  );
}
