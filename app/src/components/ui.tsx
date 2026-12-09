"use client";

import { useState, type ReactNode } from "react";

const PATHS: Record<string, ReactNode> = {
  link: <><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7" /><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7" /></>,
  play: <path d="M8 5v14l11-7z" fill="currentColor" stroke="none" />,
  folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
  copy: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 0 1 2-2h8" /></>,
  check: <path d="M5 12l5 5L20 7" />,
  chevron: <path d="M9 6l6 6-6 6" />,
  down: <path d="M6 9l6 6 6-6" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  key: <><circle cx="8" cy="15" r="4" /><path d="M11 12l9-9M16 7l3 3" /></>,
  scissors: <><circle cx="6" cy="6" r="3" /><circle cx="6" cy="18" r="3" /><path d="M8.1 8.1L20 20M8.1 15.9L20 4" /></>,
  retry: <><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v5h5" /></>,
  left: <path d="M15 6l-6 6 6 6" />,
  right: <path d="M9 6l6 6-6 6" />,
  spark: <path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" />,
};

export function Icon({ name, size = 16 }: { name: keyof typeof PATHS | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{PATHS[name]}</svg>
  );
}

export function Seg<T extends string>({ items, value, onChange }: {
  items: string[][]; value: T; onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="radiogroup">
      {items.map(([v, l]) => (
        <button key={v} role="radio" aria-checked={v === value} className={v === value ? "on" : ""}
          onClick={() => onChange(v as T)}>{l}</button>
      ))}
    </div>
  );
}

export function Chips({ items, value, onChange, cols }: {
  items: string[][]; value: string; onChange: (v: string) => void; cols?: 3 | 4;
}) {
  return (
    <div className={`chips ${cols ? `g${cols}` : ""}`}>
      {items.map(([v, l]) => (
        <button key={v} className={value === v ? "on" : ""} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  );
}

export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label?: string }) {
  return (
    <button role="switch" aria-checked={on} aria-label={label} className={`toggle ${on ? "on" : ""}`}
      onClick={() => onChange(!on)}><span /></button>
  );
}

export function ToggleRow({ title, hint, on, onChange, beta }: {
  title: string; hint?: ReactNode; on: boolean; onChange: (v: boolean) => void; beta?: boolean;
}) {
  return (
    <div className="tg">
      <div>
        <div className="t">{title}{beta && <span className="beta">beta</span>}</div>
        {hint && <div className="hint">{hint}</div>}
      </div>
      <Toggle on={on} onChange={onChange} label={title} />
    </div>
  );
}

export function Section({ title, summary, open, onToggle, children }: {
  title: string; summary: string; open: boolean; onToggle: () => void; children: ReactNode;
}) {
  return (
    <div className="sect">
      <button className="head" onClick={onToggle} aria-expanded={open}>
        <span className="htitle">{title}</span>
        <span className="hsum">{summary}</span>
        <span className={`chev ${open ? "open" : ""}`} style={{ gridRow: "1 / span 2", gridColumn: 2, alignSelf: "center", display: "flex" }}>
          <Icon name="chevron" size={14} />
        </span>
      </button>
      {open && <div className="content">{children}</div>}
    </div>
  );
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button onClick={async () => {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    }}>
      <Icon name={done ? "check" : "copy"} size={14} />{done ? "Tersalin" : label}
    </button>
  );
}

export const fmt = (s = 0) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export const fmtDate = (sec: number) => new Date(sec * 1000).toLocaleString("id-ID",
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Gaya opening title & subtitle (nama = id di engine). */
export const ACCENTS: Record<string, string> = {
  lime: "#C6F432", yellow: "#FFE14D", cyan: "#3DDCFF", pink: "#FF5FA2", orange: "#FF8A1F", violet: "#A970FF",
};
export const HOOK_STYLES: [string, string][] = [
  ["bar", "Garis aksen"], ["highlight", "Highlight"], ["tape", "Pita"], ["stamp", "Cap merah"],
  ["ticker", "Ticker"], ["neon", "Neon"], ["serif", "Serif"], ["sticker", "Stiker"], ["box", "Kotak atas"],
];
export const SUB_STYLES: [string, string][] = [
  ["bold_pop", "Bold Pop"], ["pill", "Pill"], ["punch", "Punch"], ["word_pop", "Word Pop"], ["neon", "Neon"],
  ["editorial", "Editorial"], ["karaoke", "Karaoke"], ["clean_minimal", "Clean"], ["boxed", "Boxed"], ["none", "Tanpa"],
];
const accentColor = (a: string) => ACCENTS[a] ?? a;

function HookSample({ style, a, b }: { style: string; a: string; b: string }) {
  if (style === "box") return <div className="hs-box">{`${a} ${b}`.toUpperCase()}</div>;
  if (style === "ticker") return <div className="hs-ticker"><span className="k">{a.toUpperCase()}</span><span className="band">{b.toUpperCase()}</span></div>;
  const up = style === "tape" || style === "stamp";
  return (
    <div className={`hs hs-${style}`}>
      {style === "bar" && <span className="hs-barline" />}
      <div className="hs-txt">
        <div className="l1"><span>{up ? a.toUpperCase() : a}</span></div>
        <div className="l2"><span>{up ? b.toUpperCase() : b}</span></div>
      </div>
      {style === "serif" && <span className="hs-rule" />}
    </div>
  );
}

/** Preview mini 9:16 untuk opening title. Animasi diputar ulang tiap gaya/warna berubah. */
export function OpeningPreview({ style, accent, lines, pos = "middle" }: {
  style: string; accent: string; lines?: [string, string]; pos?: string;
}) {
  const [a, b] = lines ?? ["Lucia Mengungkap", "Rahasia Besar"];
  const [tick, setTick] = useState(0);
  return (
    <button className="op-prev" onClick={() => setTick((t) => t + 1)} title="Putar ulang animasi"
      style={{ ["--acc" as string]: accentColor(accent) }}>
      <div key={`${style}-${accent}-${tick}`} className={`op is-${style} pos-${pos}`}>
        <HookSample style={style} a={a} b={b} />
      </div>
      <div className="op-sub">YEAH <b>I</b> MEAN</div>
    </button>
  );
}

function SubSample({ style }: { style: string }) {
  if (style === "none") return <span className="ss-none">—</span>;
  if (style === "word_pop") return <span className="ss ss-word_pop">BIKIN</span>;
  const lower = style === "editorial" || style === "clean_minimal" || style === "boxed";
  const w = lower ? ["bikin", "penasaran", "banget"] : ["BIKIN", "PENASARAN", "BANGET"];
  return <span className={`ss ss-${style}`}>{w.map((x, i) => <span key={i} className={i === 1 ? "on" : ""}>{x}</span>)}</span>;
}

/** Galeri pilihan gaya: tile dengan preview + label. kind: "hook" | "sub". */
export function StyleGallery({ kind, value, accent, onChange, cols = 3 }: {
  kind: "hook" | "sub"; value: string; accent: string; onChange: (v: string) => void; cols?: number;
}) {
  const items = kind === "hook" ? HOOK_STYLES : SUB_STYLES;
  return (
    <div className="gallery" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)`, ["--acc" as string]: accentColor(accent) }}>
      {items.map(([k, label]) => (
        <button key={k} className={`gtile ${value === k ? "on" : ""}`} onClick={() => onChange(k)} title={label}>
          <div className={`gprev ${kind}`}>
            {kind === "hook" ? <div className={`op is-${k} tile`}><HookSample style={k} a="Wait" b="For It" /></div> : <SubSample style={k} />}
          </div>
          <span className="glabel">{label}</span>
        </button>
      ))}
    </div>
  );
}

export function Swatches({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="swatches" role="radiogroup">
      {Object.entries(ACCENTS).map(([k, c]) => (
        <button key={k} role="radio" aria-checked={value === k} aria-label={k} title={k}
          className={value === k ? "on" : ""} style={{ background: c }} onClick={() => onChange(k)} />
      ))}
    </div>
  );
}

/** Logo TeknaClip: play "terpotong" (handle trim + segitiga play) di kotak ungu. */
export function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg viewBox="100 100 824 824" width={size} height={size} aria-hidden="true">
      <defs>
        <linearGradient id="tkg" x1="0" y1="0" x2="0.35" y2="1">
          <stop offset="0" stopColor="#9B6BFF" /><stop offset="1" stopColor="#5A1EC8" />
        </linearGradient>
      </defs>
      <rect x="100" y="100" width="824" height="824" rx="186" fill="url(#tkg)" />
      <g transform="translate(-24 0)" fill="#fff" stroke="#fff" strokeWidth="22" strokeLinejoin="round">
        <path d="M395 330 L490 384.9 L490 639.1 L395 694 Z" /><path d="M545 416.7 L720 512 L545 607.3 Z" />
      </g>
    </svg>
  );
}
