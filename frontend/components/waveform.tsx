"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "@/lib/i18n";
import type { WaveformPayload } from "@/lib/types";

const LAYOUT: string[][] = [
  ["I", "aVR", "V1", "V4"],
  ["II", "aVL", "V2", "V5"],
  ["III", "aVF", "V3", "V6"],
];

function cssVar(name: string): string {
  if (typeof window === "undefined") return "#000";
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#000";
}

function useElementWidth<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width ?? 0;
      setWidth(w);
    });
    ro.observe(el);
    setWidth(el.getBoundingClientRect().width);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

interface CanvasProps {
  width: number;
  height: number;
  draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void;
  className?: string;
  onClick?: (x: number, y: number) => void;
  ariaLabel: string;
}

function Canvas({ width, height, draw, className, onClick, ariaLabel }: CanvasProps) {
  const ref = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || width <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    draw(ctx, width, height);
  }, [width, height, draw]);

  return (
    <canvas
      ref={ref}
      role="img"
      aria-label={ariaLabel}
      style={{ width: width || "100%", height }}
      className={className}
      onClick={(e) => {
        if (!onClick) return;
        const rect = e.currentTarget.getBoundingClientRect();
        onClick(e.clientX - rect.left, e.clientY - rect.top);
      }}
    />
  );
}

/* ------------------------------------------------------------------ *
 * 12-lead sheet: 3×4 of 2.5 s + a full-length rhythm strip.
 * ------------------------------------------------------------------ */
export function TwelveLead({
  waveform,
  selectedLead,
  onSelectLead,
  highlightBeats,
  compact = false,
}: {
  waveform: WaveformPayload;
  selectedLead?: string | null;
  onSelectLead?: (lead: string) => void;
  highlightBeats?: number[];
  compact?: boolean;
}) {
  const { pick } = useI18n();
  const [wrapRef, width] = useElementWidth<HTMLDivElement>();
  const cellH = compact ? 62 : 74;
  const rhythmH = compact ? 54 : 64;
  const headerH = 8;
  const height = LAYOUT.length * cellH + rhythmH + headerH * 2;

  const leads = waveform.lead_order;
  const duration = Math.max(0.5, waveform.duration_s);

  const highlightR = useMemo(() => {
    const set = new Set(highlightBeats ?? []);
    return waveform.r_peaks_ms.filter((_, i) => set.has(i + 1));
  }, [highlightBeats, waveform.r_peaks_ms]);

  const draw = useCallback(
    (ctx: CanvasRenderingContext2D, w: number, h: number) => {
      const grid = cssVar("--grid-major");
      const gridMinor = cssVar("--grid-minor");
      const waveColor = cssVar("--wave");
      const accent = cssVar("--accent");
      const muted = cssVar("--muted");
      const urgent = cssVar("--urgent");
      const surface = cssVar("--surface");

      ctx.fillStyle = surface;
      ctx.fillRect(0, 0, w, h);

      const cellW = w / 4;
      const colDur = duration / 4;
      const pxPerMmX = cellW / (colDur * 25);
      const pxPerMv = Math.min(pxPerMmX * 10, cellH * 0.34);
      const labelPad = compact ? 14 : 16;

      const drawGrid = (x0: number, y0: number, ww: number, hh: number) => {
        const minor = pxPerMmX;
        ctx.strokeStyle = gridMinor;
        ctx.lineWidth = 1;
        for (let x = 0; x <= ww; x += minor * 1) {
          ctx.beginPath();
          ctx.moveTo(Math.round(x0 + x) + 0.5, y0);
          ctx.lineTo(Math.round(x0 + x) + 0.5, y0 + hh);
          ctx.stroke();
        }
        for (let y = 0; y <= hh; y += minor) {
          ctx.beginPath();
          ctx.moveTo(x0, Math.round(y0 + y) + 0.5);
          ctx.lineTo(x0 + ww, Math.round(y0 + y) + 0.5);
          ctx.stroke();
        }
        ctx.strokeStyle = grid;
        for (let x = 0; x <= ww; x += minor * 5) {
          ctx.beginPath();
          ctx.moveTo(Math.round(x0 + x) + 0.5, y0);
          ctx.lineTo(Math.round(x0 + x) + 0.5, y0 + hh);
          ctx.stroke();
        }
        for (let y = 0; y <= hh; y += minor * 5) {
          ctx.beginPath();
          ctx.moveTo(x0, Math.round(y0 + y) + 0.5);
          ctx.lineTo(x0 + ww, Math.round(y0 + y) + 0.5);
          ctx.stroke();
        }
      };

      const drawLead = (lead: string, x0: number, y0: number, ww: number, hh: number, t0: number, t1: number, emphasised: boolean) => {
        const samples = waveform.leads[lead];
        if (!samples || samples.length === 0) {
          ctx.fillStyle = muted;
          ctx.font = `500 10px ui-monospace, monospace`;
          ctx.fillText("—", x0 + ww / 2 - 3, y0 + hh / 2);
          return;
        }
        const fs = waveform.fs;
        const i0 = Math.max(0, Math.floor(t0 * fs));
        const i1 = Math.min(samples.length, Math.ceil(t1 * fs));
        const base = y0 + hh / 2;
        const denom = Math.max(1, i1 - i0 - 1);

        // finding beats
        if (emphasised && highlightR.length) {
          ctx.fillStyle = `color-mix(in oklab, ${urgent} 14%, transparent)`;
          for (const r of highlightR) {
            if (r < t0 * 1000 || r > t1 * 1000) continue;
            const x = x0 + ((r / 1000 - t0) / Math.max(0.001, t1 - t0)) * ww;
            ctx.fillRect(x - 6, y0, 12, hh);
          }
        }

        ctx.strokeStyle = emphasised ? accent : waveColor;
        ctx.lineWidth = emphasised ? 1.9 : 1.45;
        ctx.lineJoin = "round";
        ctx.beginPath();
        let started = false;
        for (let i = i0; i < i1; i += 1) {
          const v = samples[i];
          if (v === null || v === undefined || Number.isNaN(v)) {
            started = false;
            continue;
          }
          const x = x0 + ((i - i0) / denom) * ww;
          const y = base - v * pxPerMv;
          if (!started) {
            ctx.moveTo(x, y);
            started = true;
          } else {
            ctx.lineTo(x, y);
          }
        }
        ctx.stroke();

        // lead label + calibration tick
        ctx.fillStyle = emphasised ? accent : muted;
        ctx.font = `600 ${compact ? 9 : 10}px ui-monospace, monospace`;
        ctx.fillText(lead, x0 + 4, y0 + labelPad - 4);
        ctx.strokeStyle = muted;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x0 + ww - 14, y0 + hh - 6);
        ctx.lineTo(x0 + ww - 14, y0 + hh - 6 - pxPerMv);
        ctx.stroke();
      };

      LAYOUT.forEach((row, r) => {
        row.forEach((lead, c) => {
          const x0 = c * cellW;
          const y0 = headerH + r * cellH;
          drawGrid(x0, y0, cellW, cellH);
          if (leads.includes(lead)) {
            drawLead(lead, x0, y0, cellW, cellH, c * colDur, (c + 1) * colDur, selectedLead === lead);
          } else {
            ctx.fillStyle = muted;
            ctx.font = "500 10px system-ui";
            ctx.fillText("not readable", x0 + 6, y0 + cellH / 2);
            ctx.fillText(lead, x0 + 4, y0 + labelPad - 4);
          }
          ctx.strokeStyle = grid;
          ctx.lineWidth = 1;
          ctx.strokeRect(x0 + 0.5, y0 + 0.5, cellW - 1, cellH - 1);
        });
      });

      // rhythm strip
      const stripLead = leads.includes("II") ? "II" : leads[0];
      const ry = headerH + LAYOUT.length * cellH;
      drawGrid(0, ry, w, rhythmH);
      ctx.strokeStyle = grid;
      ctx.strokeRect(0.5, ry + 0.5, w - 1, rhythmH - 1);
      if (stripLead) drawLead(stripLead, 0, ry, w, rhythmH, 0, duration, true);

      // r-peak ticks on the strip
      ctx.strokeStyle = accent;
      ctx.globalAlpha = 0.5;
      for (const r of waveform.r_peaks_ms) {
        const x = (r / 1000 / duration) * w;
        ctx.beginPath();
        ctx.moveTo(x, ry);
        ctx.lineTo(x, ry + 4);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      ctx.fillStyle = muted;
      ctx.font = "500 9px system-ui";
      ctx.fillText(
        `${waveform.mm_per_s} mm/s · ${waveform.mm_per_mv} mm/mV · ${duration.toFixed(1)} s`,
        4,
        h - 2,
      );
    },
    [waveform, selectedLead, highlightR, cellH, rhythmH, headerH, height, duration, compact],
  );

  return (
    <div ref={wrapRef} className="w-full">
      <Canvas
        width={width}
        height={height}
        draw={draw}
        className="w-full cursor-crosshair rounded-lg"
        ariaLabel={pick("Twelve-lead ECG with digitised waveform", "डिजिटाइज़ तरंग के साथ 12-लीड ईसीजी")}
        onClick={(x, y) => {
          if (!onSelectLead) return;
          const col = Math.min(3, Math.max(0, Math.floor(x / (width / 4))));
          const row = Math.min(2, Math.max(0, Math.floor((y - headerH) / cellH)));
          if (y > headerH + LAYOUT.length * cellH) {
            onSelectLead(leads.includes("II") ? "II" : leads[0]);
            return;
          }
          const lead = LAYOUT[row]?.[col];
          if (lead) onSelectLead(lead);
        }}
      />
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Single-lead zoom with caliper. Two draggable handles report Δt/ΔmV.
 * ------------------------------------------------------------------ */
export function LeadCaliper({
  waveform,
  lead,
  highlightBeats,
  height = 210,
}: {
  waveform: WaveformPayload;
  lead: string;
  highlightBeats?: number[];
  height?: number;
}) {
  const { t, pick } = useI18n();
  const [wrapRef, width] = useElementWidth<HTMLDivElement>();
  const [handles, setHandles] = useState<[number, number] | null>(null);
  const [active, setActive] = useState<0 | 1 | null>(null);
  const samples = waveform.leads[lead] ?? [];
  const duration = Math.max(0.5, waveform.duration_s);
  const fs = waveform.fs;

  const pxPerMv = useMemo(() => {
    const pxPerMm = width / (duration * 25);
    return Math.min(pxPerMm * waveform.mm_per_mv, height * 0.36);
  }, [width, duration, height, waveform.mm_per_mv]);

  const baseline = useMemo(() => {
    const vals = samples.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
    if (vals.length === 0) return 0;
    const sorted = [...vals].sort((a, b) => a - b);
    return sorted[Math.floor(sorted.length / 2)];
  }, [samples]);

  const sampleAt = useCallback(
    (x: number): number => {
      if (!samples.length) return 0;
      const idx = Math.min(samples.length - 1, Math.max(0, Math.round((x / Math.max(1, width)) * (samples.length - 1))));
      return samples[idx] ?? 0;
    },
    [samples, width],
  );

  useEffect(() => {
    if (!width) return;
    setHandles((h) => h ?? [width * 0.32, width * 0.46]);
  }, [width]);

  const draw = useCallback(
    (ctx: CanvasRenderingContext2D, w: number, h: number) => {
      const grid = cssVar("--grid-major");
      const gridMinor = cssVar("--grid-minor");
      const waveColor = cssVar("--wave");
      const accent = cssVar("--accent");
      const muted = cssVar("--muted");
      const urgent = cssVar("--urgent");
      const surface = cssVar("--surface");

      ctx.fillStyle = surface;
      ctx.fillRect(0, 0, w, h);

      const pxPerMmX = w / (duration * 25);
      for (let x = 0; x <= w; x += Math.max(3, pxPerMmX)) {
        ctx.strokeStyle = gridMinor;
        ctx.beginPath();
        ctx.moveTo(Math.round(x) + 0.5, 0);
        ctx.lineTo(Math.round(x) + 0.5, h);
        ctx.stroke();
      }
      for (let x = 0; x <= w; x += Math.max(15, pxPerMmX * 5)) {
        ctx.strokeStyle = grid;
        ctx.beginPath();
        ctx.moveTo(Math.round(x) + 0.5, 0);
        ctx.lineTo(Math.round(x) + 0.5, h);
        ctx.stroke();
      }
      for (let y = 0; y <= h; y += Math.max(3, pxPerMmX)) {
        ctx.strokeStyle = gridMinor;
        ctx.beginPath();
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(w, Math.round(y) + 0.5);
        ctx.stroke();
      }
      for (let y = 0; y <= h; y += Math.max(15, pxPerMmX * 5)) {
        ctx.strokeStyle = grid;
        ctx.beginPath();
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(w, Math.round(y) + 0.5);
        ctx.stroke();
      }

      const base = h / 2;
      // highlighted (finding) beats
      const hl = new Set(highlightBeats ?? []);
      waveform.r_peaks_ms.forEach((r, i) => {
        if (!hl.has(i + 1)) return;
        const x = (r / 1000 / duration) * w;
        ctx.fillStyle = `color-mix(in oklab, ${urgent} 12%, transparent)`;
        ctx.fillRect(x - 10, 0, 20, h);
      });

      ctx.strokeStyle = waveColor;
      ctx.lineWidth = 1.9;
      ctx.lineJoin = "round";
      ctx.beginPath();
      const step = Math.max(1, Math.floor(samples.length / (w * 2)));
      let started = false;
      for (let i = 0; i < samples.length; i += step) {
        const v = samples[i];
        if (v === null || Number.isNaN(v)) {
          started = false;
          continue;
        }
        const x = (i / Math.max(1, samples.length - 1)) * w;
        const y = base - (v - baseline) * pxPerMv;
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else ctx.lineTo(x, y);
      }
      ctx.stroke();

      // caliper
      if (handles) {
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.5;
        handles.forEach((hx, idx) => {
          ctx.setLineDash(idx === active ? [] : [4, 3]);
          ctx.beginPath();
          ctx.moveTo(hx, 8);
          ctx.lineTo(hx, h - 8);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = accent;
          ctx.beginPath();
          ctx.arc(hx, 8, 4, 0, Math.PI * 2);
          ctx.fill();
          ctx.beginPath();
          ctx.arc(hx, h - 8, 4, 0, Math.PI * 2);
          ctx.fill();
        });
        const [a, b] = handles;
        const yA = base - (sampleAt(a) - baseline) * pxPerMv;
        const yB = base - (sampleAt(b) - baseline) * pxPerMv;
        ctx.strokeStyle = accent;
        ctx.globalAlpha = 0.35;
        ctx.beginPath();
        ctx.moveTo(a, (yA + yB) / 2);
        ctx.lineTo(b, (yA + yB) / 2);
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      ctx.fillStyle = muted;
      ctx.font = `600 10px ui-monospace, monospace`;
      ctx.fillText(lead, 6, 14);
    },
    [samples, duration, pxPerMv, baseline, handles, active, highlightBeats, waveform.r_peaks_ms, sampleAt, width, height],
  );

  const metrics = useMemo(() => {
    if (!handles || width <= 0) return null;
    const [a, b] = handles;
    const dtMs = (Math.abs(b - a) / width) * duration * 1000;
    const dvMv = ((sampleAt(b) - sampleAt(a)) as number) * 1;
    const dtSamples = Math.round((Math.abs(b - a) / width) * (samples.length - 1));
    const dtFromSamples = (dtSamples / fs) * 1000;
    return {
      dtMs: dtFromSamples || dtMs,
      dvMv,
      hr: dtFromSamples > 0 ? 60000 / dtFromSamples : 0,
    };
  }, [handles, width, duration, sampleAt, samples.length, fs]);

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!handles) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const d0 = Math.abs(x - handles[0]);
    const d1 = Math.abs(x - handles[1]);
    const idx = d0 <= d1 ? 0 : 1;
    setActive(idx);
    const next: [number, number] = [...handles] as [number, number];
    next[idx] = x;
    setHandles(next);
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (active === null || !handles) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.min(rect.width, Math.max(0, e.clientX - rect.left));
    const next: [number, number] = [...handles] as [number, number];
    next[active] = x;
    setHandles(next);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (active === null || !handles) return;
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const delta = e.key === "ArrowLeft" ? -1 : 1;
    const next: [number, number] = [...handles] as [number, number];
    next[active] = Math.min(width, Math.max(0, next[active] + delta));
    setHandles(next);
  };

  return (
    <div>
      <div
        ref={wrapRef}
        className="relative touch-none select-none"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={() => setActive(null)}
        onPointerCancel={() => setActive(null)}
        onKeyDown={onKeyDown}
        tabIndex={0}
        role="application"
        aria-label={pick(`Caliper on lead ${lead}`, `लीड ${lead} पर कैलिपर`)}
      >
        <Canvas
          width={width}
          height={height}
          draw={draw}
          className="w-full rounded-lg"
          ariaLabel={pick(`Lead ${lead} with caliper`, `कैलिपर के साथ लीड ${lead}`)}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-accent" />
          {t("interval")}: <span className="num font-semibold text-ink">{metrics ? `${metrics.dtMs.toFixed(0)} ms` : "—"}</span>
        </span>
        <span>
          {t("amplitude")}: <span className="num font-semibold text-ink">{metrics ? `${metrics.dvMv.toFixed(2)} mV` : "—"}</span>
        </span>
        <span>
          {t("instantHr")}: <span className="num font-semibold text-ink">{metrics && metrics.hr > 0 ? `${metrics.hr.toFixed(0)} bpm` : "—"}</span>
        </span>
        <button onClick={() => setHandles(null)} className="ml-auto text-[11px] font-medium text-accent hover:underline">
          {t("resetZoom")}
        </button>
      </div>
      <p className="mt-1 text-[10px] text-muted">{t("caliperHint")}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Original photo with the detected lead boxes + digitised trace overlay.
 * ------------------------------------------------------------------ */
export function OriginalPhoto({
  src,
  boxes,
  waveform,
  mode,
  highlightLeads,
}: {
  src: string;
  boxes: WaveformPayload["lead_boxes"];
  waveform: WaveformPayload;
  mode: "original" | "overlay";
  highlightLeads?: string[];
}) {
  const { pick } = useI18n();
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);

  useEffect(() => {
    const img = new Image();
    img.onload = () => setSize({ w: img.naturalWidth, h: img.naturalHeight });
    img.src = src;
  }, [src]);

  const draw = useCallback(
    (ctx: CanvasRenderingContext2D, w: number, h: number) => {
      const img = imgRef.current;
      const accent = cssVar("--accent");
      if (img && img.complete && size) {
        ctx.drawImage(img, 0, 0, w, h);
      }
      if (!size) return;
      const sx = w / size.w;
      const sy = h / size.h;
      const emphasis = new Set(highlightLeads ?? []);
      for (const [lead, box] of Object.entries(boxes || {})) {
        const isOn = emphasis.size === 0 || emphasis.has(lead);
        ctx.strokeStyle = accent;
        ctx.globalAlpha = isOn ? 0.85 : 0.18;
        ctx.lineWidth = isOn ? 1.4 : 1;
        ctx.strokeRect(box.x * sx, box.y * sy, box.w * sx, box.h * sy);
        ctx.globalAlpha = 1;
        if (isOn) {
          ctx.fillStyle = accent;
          ctx.font = "600 10px system-ui";
          ctx.fillText(lead, box.x * sx + 3, box.y * sy + 11);
        }
        if (mode === "overlay" && isOn) {
          const samples = waveform.leads[lead];
          if (!samples) continue;
          const bw = box.w * sx;
          const bh = box.h * sy;
          const cy = (box.y + box.h / 2) * sy;
          const amp = bh * 0.42;
          let peak = 0.001;
          for (const v of samples) if (typeof v === "number") peak = Math.max(peak, Math.abs(v));
          ctx.strokeStyle = accent;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          for (let i = 0; i < samples.length; i += 1) {
            const v = samples[i];
            if (v === null) continue;
            const x = box.x * sx + (i / samples.length) * bw;
            const y = cy - (v / peak) * amp;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          ctx.stroke();
        }
      }
    },
    [boxes, waveform.leads, mode, size, highlightLeads],
  );

  return (
    <div className="relative overflow-hidden rounded-lg border border-line bg-surface-2">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img ref={imgRef} src={src} alt={pick("Original ECG recording", "मूल ईसीजी रिकॉर्डिंग")} className="hidden" />
      {size ? (
        <CanvasInline size={size} draw={draw} label={pick("Original ECG with detected leads", "पहचानी गई लीड के साथ मूल ईसीजी")} />
      ) : (
        <div className="skeleton h-64 w-full" />
      )}
    </div>
  );
}

function CanvasInline({
  size,
  draw,
  label,
}: {
  size: { w: number; h: number };
  draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void;
  label: string;
}) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const [wrapRef, width] = useElementWidth<HTMLDivElement>();
  const height = width > 0 ? (width * size.h) / size.w : 0;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || width <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    draw(ctx, width, height);
  }, [width, height, draw]);

  return (
    <div ref={wrapRef} className="w-full">
      <canvas ref={ref} role="img" aria-label={label} style={{ width: "100%", height }} />
    </div>
  );
}
