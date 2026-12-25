/** Reports' charts: plain inline SVG and flex boxes, coloured only through
 * the tokens (reports.css): every mark is a grey mixed from --text, the
 * current or picked one the strongest; amber or red only on a mark that
 * means "needs you" or "failed" (SPEC §4.3.1). Ported from the Usage
 * Optimizer's charts.js (gauge, ring, window bars, uptime strip, token
 * columns) and the Workflow report's bars, so the same data draws the same
 * shapes. */

import type { ReactNode } from "react";
import { fmtClock, fmtDay, fmtTokensShort, stateLabel } from "./reportsModel";

/** Six greys, told apart in order (reports.css .rpt-shade-0…5). */
export const SHADES = 6;

/** A phase's grey: its place among the phases shown. */
export function shadeOf(id: string, order: readonly string[]): number {
  const i = order.indexOf(id);
  return (i < 0 ? order.length : i) % SHADES;
}

export function Swatch({ shade }: { shade: number }) {
  return <i className={"rpt-swatch rpt-shade-" + shade} aria-hidden="true" />;
}

/** A stacked bar of shares; each piece titled, labelled inside when wide. */
export function StackBar({ pieces, big = false, label }: { pieces: { key: string; label: string; share: number; shade: number; title: string }[]; big?: boolean; label?: string }) {
  return (
    <div className={"rpt-stack" + (big ? " rpt-stack-big" : "")} role="img" aria-label={label || pieces.map((p) => p.title).join(", ")}>
      {pieces.map((p) => (
        <span key={p.key} className={"rpt-stack-seg rpt-shade-" + p.shade} style={{ flexGrow: p.share }} title={p.title}>
          {big && p.share >= 0.08 ? <span className="rpt-stack-in">{p.label + " " + Math.round(p.share * 100) + "%"}</span> : null}
        </span>
      ))}
    </div>
  );
}

/** A unit's real timeline: pieces placed on a time axis. */
export function TimelineStrip({ segs, shadeFor, titleFor }: { segs: { ph: string; start: number; end: number }[]; shadeFor(ph: string): number; titleFor(s: { ph: string; start: number; end: number }): string }) {
  if (!segs.length) return <div className="rpt-strip" />;
  const a = segs[0].start;
  const span = Math.max(1, segs[segs.length - 1].end - a);
  return (
    <div className="rpt-strip">
      {segs.map((s, i) => (
        <span
          key={i}
          className={"rpt-strip-seg rpt-shade-" + shadeFor(s.ph)}
          title={titleFor(s)}
          style={{ left: ((100 * (s.start - a)) / span).toFixed(3) + "%", width: Math.max(0.15, (100 * (s.end - s.start)) / span).toFixed(3) + "%" }}
        />
      ))}
    </div>
  );
}

/** Columns over weeks: the value above, the label under, the last (now)
 * the strongest grey. `empty` columns draw a hairline. */
export function Columns({
  cols,
  label,
  className,
}: {
  cols: { key: string; h: number; top: ReactNode; bottom: ReactNode; title: string; empty?: boolean; now?: boolean; faint?: boolean }[];
  label: string;
  className?: string;
}) {
  return (
    <div className={"rpt-cols" + (className ? " " + className : "")} role="img" aria-label={label}>
      {cols.map((c) => (
        <div key={c.key} className={"rpt-col" + (c.now ? " is-now" : "")} title={c.title}>
          <div className="rpt-col-top">{c.top}</div>
          <div className="rpt-col-plot">
            <span className={"rpt-col-bar" + (c.empty ? " is-empty" : "") + (c.faint ? " is-faint" : "")} style={{ height: (c.empty ? 0 : Math.max(0, Math.min(100, c.h))).toFixed(1) + "%" }} />
          </div>
          <div className="rpt-col-label">{c.bottom}</div>
        </div>
      ))}
    </div>
  );
}

/** A horizontal gauge: the used share, a tick where even pace would be,
 * the projection as a lighter tail. `hot` (draining fast) is amber. */
export function Gauge({ pct, elapsedFrac, projected, hot }: { pct: number; elapsedFrac?: number | null; projected?: number | null; hot?: boolean }) {
  const W = 300;
  const H = 18;
  const used = Math.max(0, Math.min(100, pct || 0));
  const proj = projected !== null && projected !== undefined && projected > used ? Math.max(used, Math.min(100, projected)) : null;
  return (
    <svg className={"rpt-gauge" + (hot ? " is-hot" : "")} viewBox={"0 0 " + W + " " + H} preserveAspectRatio="none" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(used)} aria-label="Used">
      <rect x={0} y={4} width={W} height={10} rx={5} className="rpt-g-track" />
      {proj !== null && <rect x={0} y={4} width={(W * proj) / 100} height={10} rx={5} className="rpt-g-proj" />}
      {used > 0 && <rect x={0} y={4} width={Math.max(6, (W * used) / 100)} height={10} rx={5} className="rpt-g-used" />}
      {elapsedFrac !== null && elapsedFrac !== undefined && (
        <line x1={W * Math.max(0, Math.min(1, elapsedFrac))} x2={W * Math.max(0, Math.min(1, elapsedFrac))} y1={0} y2={H} className="rpt-g-pace" />
      )}
    </svg>
  );
}

/** The score ring: 0–100 as an arc, the number in the middle. */
export function Ring({ score, size = 72 }: { score: number | null | undefined; size?: number }) {
  const r = size / 2 - 7;
  const c = 2 * Math.PI * r;
  const has = score !== null && score !== undefined;
  return (
    <svg className="rpt-ring" viewBox={"0 0 " + size + " " + size} width={size} height={size} role="img" aria-label={has ? "Capacity used " + Math.round(score!) + "%" : "No score yet"}>
      <circle cx={size / 2} cy={size / 2} r={r} className="rpt-ring-track" />
      {has && (
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          className="rpt-ring-arc"
          strokeDasharray={c.toFixed(2)}
          strokeDashoffset={(c * (1 - Math.max(0, Math.min(100, score!)) / 100)).toFixed(2)}
          transform={"rotate(-90 " + size / 2 + " " + size / 2 + ")"}
        />
      )}
      <text x={size / 2} y={size / 2 + (size > 60 ? 7 : 5)} textAnchor="middle" className="rpt-ring-num" style={{ fontSize: size > 60 ? 20 : 14 }}>
        {has ? Math.round(score!) + (size > 60 ? "%" : "") : "–"}
      </text>
    </svg>
  );
}

function ticks(since: number, now: number, n = 6) {
  const out: { t: number; label: string; anchor: "start" | "middle" | "end" }[] = [];
  for (let i = 0; i <= n; i++) {
    const t = since + ((now - since) * i) / n;
    out.push({ t, label: now - since > 2 * 86400 ? fmtDay(t) : fmtClock(t), anchor: i === 0 ? "start" : i === n ? "end" : "middle" });
  }
  return out;
}

/** One bar per plan window at its reset time; height is how much was used.
 * Mostly-attended bars the strong grey, the rest lighter; the live one
 * outlined. */
export function WindowBars({ windows, since, now, windowHours }: { windows: NonNullable<import("./reportsModel").OptProvider["windows"]>; since: number; now: number; windowHours?: number }) {
  const W = 640;
  const H = 150;
  const padL = 30;
  const padB = 22;
  const padT = 8;
  const plotW = W - padL - 6;
  const plotH = H - padB - padT;
  const x = (t: number) => padL + ((t - since) / Math.max(1, now - since)) * plotW;
  const span = ((windowHours || 0) > 0 ? windowHours! * 3600 : 3600) / Math.max(1, now - since);
  const barW = Math.max(3, Math.min(28, plotW * span - 2));
  return (
    <svg className="rpt-chart rpt-wbars" viewBox={"0 0 " + W + " " + H} preserveAspectRatio="none" role="img" aria-label="Window fill">
      {[0, 50, 100].map((p) => {
        const y = padT + plotH * (1 - p / 100);
        return (
          <g key={p}>
            <line x1={padL} x2={W - 6} y1={y} y2={y} className="rpt-grid" />
            <text x={padL - 4} y={y + 3} textAnchor="end" className="rpt-axis">
              {p + "%"}
            </text>
          </g>
        );
      })}
      {windows.map((w, i) => {
        const x1 = Math.max(padL, x(w.start));
        const x2 = Math.min(W - 6, x(Math.min(w.end, now)));
        const bw = Math.max(3, Math.min(barW, x2 - x1));
        const h = plotH * (w.final_pct / 100);
        return (
          <rect key={i} x={x1} y={padT + plotH - h} width={bw} height={Math.max(1, h)} rx={2} className={"rpt-wbar" + (w.live ? " is-live" : "") + (w.attended_share >= 0.5 ? " is-here" : "")}>
            <title>{(w.live ? "Live window · " : "Window reset " + fmtDay(w.end) + " " + fmtClock(w.end) + " · ") + w.final_pct + "% used · " + Math.round(w.attended_share * 100) + "% of it with you at the keyboard"}</title>
          </rect>
        );
      })}
      {ticks(since, now).map((t, i) => (
        <text key={i} x={x(t.t)} y={H - 6} textAnchor={t.anchor} className="rpt-axis">
          {t.label}
        </text>
      ))}
    </svg>
  );
}

/** One cell per bucket by state, a thin "you were here" row on top. */
export function UptimeStrip({ buckets, since, now }: { buckets: NonNullable<import("./reportsModel").OptProvider["timeline"]>; since: number; now: number }) {
  const W = 640;
  const H = 44;
  const cw = W / (buckets.length || 1);
  return (
    <svg className="rpt-chart rpt-uptime" viewBox={"0 0 " + W + " " + H} preserveAspectRatio="none" role="img" aria-label="Uptime">
      {buckets.map((b, i) => (
        <g key={i}>
          <rect x={i * cw} y={10} width={cw + 0.5} height={22} className={"rpt-cell is-" + b.state}>
            <title>{fmtDay(b.t) + " " + fmtClock(b.t) + " · " + stateLabel(b.state) + (b.att ? " · you were here" : "") + (b.pct !== null && b.pct !== undefined ? " · window " + b.pct + "%" : "")}</title>
          </rect>
          {b.att && <rect x={i * cw} y={3} width={cw + 0.5} height={4} className="rpt-att" />}
        </g>
      ))}
      {ticks(since, now).map((t, i) => (
        <text key={i} x={(W * i) / 6} y={H - 2} textAnchor={t.anchor} className="rpt-axis">
          {t.label}
        </text>
      ))}
    </svg>
  );
}

/** Tokens per bucket as columns. */
export function TokenColumns({ points, since, now }: { points: { t: number; tokens: number }[]; since: number; now: number }) {
  const W = 640;
  const H = 70;
  const cw = W / (points.length || 1);
  const max = Math.max(1, ...points.map((p) => p.tokens));
  return (
    <svg className="rpt-chart rpt-spark" viewBox={"0 0 " + W + " " + H} preserveAspectRatio="none" role="img" aria-label="Tokens">
      {points.map((p, i) =>
        p.tokens ? (
          <rect key={i} x={i * cw + 0.5} y={H - 14 - ((H - 16) * p.tokens) / max} width={Math.max(1, cw - 1)} height={((H - 16) * p.tokens) / max} className="rpt-spark-bar">
            <title>{fmtDay(p.t) + " " + fmtClock(p.t) + " · " + fmtTokensShort(p.tokens) + " tokens"}</title>
          </rect>
        ) : null
      )}
      <text x={2} y={10} className="rpt-axis">
        {"peak " + fmtTokensShort(max)}
      </text>
      {ticks(since, now).map((t, i) => (
        <text key={i} x={(W * i) / 6} y={H - 2} textAnchor={t.anchor} className="rpt-axis">
          {t.label}
        </text>
      ))}
    </svg>
  );
}

/** A thin share track with its number: "Most sent back". */
export function ShareTrack({ share, label }: { share: number; label: string }) {
  return (
    <span className="rpt-track" role="img" aria-label={label}>
      <span className="rpt-track-fill" style={{ width: (100 * Math.max(0, Math.min(1, share))).toFixed(1) + "%" }} />
    </span>
  );
}
