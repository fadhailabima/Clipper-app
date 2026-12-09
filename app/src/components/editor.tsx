"use client";

import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { api, type ClipEdit, type Job, type SubEdit, type SubLine, type Window } from "../lib/engine";
import { Chips, Icon, OpeningPreview, Seg, StyleGallery, Swatches, Toggle } from "./ui";

const LAYOUTS = [["auto", "Auto"], ["split", "Split"], ["reaction", "Stream"], ["blur", "Blur"], ["crop", "Crop"], ["16:9", "16:9"]];
const HOOK_POS = [["middle", "Tengah"], ["top", "Atas"]];
const MIN_LEN = 3;

const t2 = (s: number) => {
  const m = Math.floor(s / 60);
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, "0")}`;
};

/** Bar rentang: dua handle di atas jendela waktu [win.start, win.end], snap ke batas kata saat dilepas. */
function RangeBar({ win, start, end, onChange, snap }: {
  win: Window; start: number; end: number; onChange: (a: number, b: number) => void;
  snap: (t: number, edge: "s" | "e") => number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<"s" | "e" | "m" | null>(null);
  const grab = useRef(0);
  const span = win.end - win.start || 1;
  const pct = (t: number) => `${((t - win.start) / span) * 100}%`;
  const at = (x: number) => {
    const r = ref.current!.getBoundingClientRect();
    return win.start + Math.min(1, Math.max(0, (x - r.left) / r.width)) * span;
  };
  const down = (k: "s" | "e" | "m") => (e: RPointerEvent) => {
    e.stopPropagation();
    drag.current = k;
    grab.current = at(e.clientX) - start;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };
  const move = (e: RPointerEvent) => {
    const k = drag.current;
    if (!k) return;
    const t = at(e.clientX);
    if (k === "s") onChange(Math.min(t, end - MIN_LEN), end);
    else if (k === "e") onChange(start, Math.max(t, start + MIN_LEN));
    else {
      const len = end - start;
      const a = Math.min(Math.max(win.start, t - grab.current), win.end - len);
      onChange(a, a + len);
    }
  };
  const up = () => {
    const k = drag.current;
    drag.current = null;
    if (k === "s") onChange(snap(start, "s"), end);
    else if (k === "e") onChange(start, snap(end, "e"));
    else if (k === "m") { const a = snap(start, "s"); onChange(a, snap(a + (end - start), "e")); }
  };
  // jejak kata: garis tipis tiap kata supaya terlihat bagian yang ada suaranya
  return (
    <div className="rbar" ref={ref} onPointerMove={move} onPointerUp={up}>
      <div className="rwords">
        {win.words.map((w, i) => <span key={i} style={{ left: pct(w.s), width: `${((w.e - w.s) / span) * 100}%` }} />)}
      </div>
      <div className="rsel" style={{ left: pct(start), width: `calc(${pct(end)} - ${pct(start)})` }} onPointerDown={down("m")} />
      <div className="rh" style={{ left: pct(start) }} onPointerDown={down("s")}><span>{t2(start)}</span></div>
      <div className="rh e" style={{ left: pct(end) }} onPointerDown={down("e")}><span>{t2(end)}</span></div>
    </div>
  );
}

export function ClipEditor({ job, index }: { job: Job; index: number }) {
  const c = job.clips[index];
  const [win, setWin] = useState<Window | null>(null);
  const [err, setErr] = useState("");
  const [start, setStart] = useState(c.start);
  const [end, setEnd] = useState(c.end);
  const [l1, setL1] = useState("");
  const [l2, setL2] = useState("");
  const [cover, setCover] = useState(c.cover_text ?? "");
  const [o, setO] = useState<ClipEdit>({});
  const [variant, setVariant] = useState(1);
  const [sugBusy, setSugBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [lines, setLines] = useState<SubLine[] | null>(null);
  const [extra, setExtra] = useState<SubEdit[]>([]);
  const textRef = useRef<HTMLDivElement>(null);

  // reset saat pindah klip
  useEffect(() => {
    setWin(null); setErr("");
    setStart(c.start); setEnd(c.end);
    const [a, ...b] = (c.hook_text ?? "").split("|");
    setL1(a?.trim() ?? ""); setL2(b.join(" ").trim());
    setCover(c.cover_text ?? "");
    api.clipWindow(job.id, index).then((w) => {
      setWin(w);
      const p = w.options;
      setO({ layout: p.layout, subtitle: p.subtitle ?? "none", hook: p.hook, hook_style: p.hook_style, hook_pos: p.hook_pos,
        accent: p.accent, cover: p.cover, ending: p.ending });
    }).catch((e) => setErr((e as Error).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.id, index]);

  // teks subtitle: dimuat ulang tiap selesai render (rev berubah) supaya mengikuti hasil terbaru
  useEffect(() => {
    if (c.status === "queued" || c.status === "rendering") return;
    setLines(null);
    api.clipSubtitles(job.id, index).then((r) => { setLines(r.lines); setExtra(r.extra); })
      .catch(() => { setLines([]); setExtra([]); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.id, index, c.rev, c.status]);

  // kata pertama di rentang terlihat di kotak transkrip
  useEffect(() => {
    if (!win || !textRef.current) return;
    const el = textRef.current.querySelector(".in");
    if (el) (el as HTMLElement).scrollIntoView({ block: "center" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [win]);

  const snap = useMemo(() => (t: number, edge: "s" | "e") => {
    if (!win?.words.length) return t;
    let best = t, d = Infinity;
    for (const w of win.words) {
      const v = edge === "s" ? w.s : w.e;
      if (Math.abs(v - t) < d) { d = Math.abs(v - t); best = v; }
    }
    return d < 1.5 ? best : t;
  }, [win]);

  const set = <K extends keyof ClipEdit>(k: K, v: ClipEdit[K]) => setO((x) => ({ ...x, [k]: v }));
  const busy = c.status === "queued" || c.status === "rendering" || sending;
  const hookText = [l1, l2].filter((x) => x.trim()).join(" | ");
  const dirty = Math.abs(start - c.start) > 0.05 || Math.abs(end - c.end) > 0.05;
  const subEdits = (lines ?? []).filter((l) => l.text.trim() !== l.orig);
  const setLine = (i: number, text: string) => setLines((ls) => ls && ls.map((l, j) => (j === i ? { ...l, text } : l)));

  function clickWord(w: { s: number; e: number }) {
    // klik kata: sebelum tengah klip → jadi awal, sesudahnya → jadi akhir
    const mid = (start + end) / 2;
    if (w.s < mid) setStart(Math.min(w.s, end - MIN_LEN));
    else setEnd(Math.max(w.e, start + MIN_LEN));
  }

  async function suggest() {
    setSugBusy(true); setErr("");
    try {
      const r = await api.suggest(job.id, index, start, end, variant);
      const [a, ...b] = r.hook_text.split("|");
      setL1(a?.trim() ?? ""); setL2(b.join(" ").trim());
      if (r.cover_text) setCover(r.cover_text);
      setVariant((v) => v + 1);
    } catch (e) { setErr((e as Error).message); }
    setSugBusy(false);
  }

  async function render() {
    setSending(true); setErr("");
    try {
      const sub_edits = lines ? [...extra, ...subEdits.map(({ start, end, text }) => ({ start, end, text: text.trim() }))] : undefined;
      await api.renderClip(job.id, index, { ...o, start, end, hook_text: hookText, cover_text: cover, sub_edits });
    } catch (e) { setErr((e as Error).message); }
    setSending(false);
  }

  if (!win) return <div className="ed-load">{err ? <div className="err">{err}</div> : <><span className="spinner" />Memuat transkrip…</>}</div>;

  const inRange = (w: { s: number }) => w.s >= start - 0.01 && w.s < end;

  return (
    <div className="editor">
      <div className="ed-sec">
        <div className="bh"><span className="mono">RENTANG KLIP</span>
          <span className="muted small">{t2(start)} – {t2(end)} · <b>{(end - start).toFixed(1)} dtk</b>{dirty && " · diubah"}</span>
        </div>
        <RangeBar win={win} start={start} end={end} snap={snap} onChange={(a, b) => { setStart(Math.max(0, a)); setEnd(b); }} />
        <div className="nudges">
          <span className="muted small">Awal</span>
          <button onClick={() => setStart((s) => Math.max(win.start, s - 0.5))}>−0,5</button>
          <button onClick={() => setStart((s) => Math.min(end - MIN_LEN, s + 0.5))}>+0,5</button>
          <span className="muted small" style={{ marginLeft: "auto" }}>Akhir</span>
          <button onClick={() => setEnd((e) => Math.max(start + MIN_LEN, e - 0.5))}>−0,5</button>
          <button onClick={() => setEnd((e) => Math.min(win.end, e + 0.5))}>+0,5</button>
          {dirty && <button className="ghost" onClick={() => { setStart(c.start); setEnd(c.end); }}>Reset</button>}
        </div>
        <div className="ed-words" ref={textRef}>
          {win.words.map((w, i) => (
            <span key={i} className={inRange(w) ? "in" : ""} onClick={() => clickWord(w)} title={t2(w.s)}>{w.w} </span>
          ))}
        </div>
        <div className="hint">Geser handle atau klik kata: kata sebelum tengah klip jadi awal, sesudahnya jadi akhir. Hanya bagian ini yang didownload.</div>
      </div>

      <div className="ed-sec">
        <div className="bh"><span className="mono">OPENING TITLE</span>
          <Toggle on={!!o.hook} onChange={(v) => set("hook", v)} label="Opening title" />
        </div>
        {o.hook && <>
          <div className="op-row">
            <OpeningPreview style={o.hook_style ?? "bar"} accent={o.accent ?? "lime"} pos={o.hook_pos}
              lines={[l1 || "Baris pertama", l2 || "Baris kedua"]} />
            <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
              <input value={l1} onChange={(e) => setL1(e.target.value)} placeholder="Baris 1 (konteks)" maxLength={40} />
              <input value={l2} onChange={(e) => setL2(e.target.value)} placeholder="Baris 2 (punchline)" maxLength={40} />
              <button onClick={suggest} disabled={sugBusy}>
                {sugBusy ? <span className="spinner" style={{ width: 13, height: 13 }} /> : <Icon name="spark" size={13} />}Buat ulang dengan AI
              </button>
            </div>
          </div>
          <StyleGallery kind="hook" value={o.hook_style ?? "bar"} accent={o.accent ?? "lime"} onChange={(v) => set("hook_style", v)} />
          <div className="ed-row">
            <Swatches value={o.accent ?? "lime"} onChange={(v) => set("accent", v)} />
            <div style={{ width: 150 }}><Seg items={HOOK_POS} value={o.hook_pos ?? "middle"} onChange={(v) => set("hook_pos", v as "middle" | "top")} /></div>
          </div>
        </>}
      </div>

      <div className="ed-sec">
        <div className="bh"><span className="mono">COVER</span>
          <Toggle on={!!o.cover} onChange={(v) => set("cover", v)} label="Cover" />
        </div>
        {o.cover && <>
          <input value={cover} onChange={(e) => setCover(e.target.value)} placeholder="Judul cover" maxLength={60} />
          <div className="hint">Apit kata dengan <b>**dua bintang**</b> supaya berwarna aksen.</div>
        </>}
      </div>

      <div className="ed-sec">
        <div className="bh"><span className="mono">SUBTITLE</span></div>
        <StyleGallery kind="sub" value={(o.subtitle as string) ?? "none"} accent={o.accent ?? "lime"} onChange={(v) => set("subtitle", v)} />
        {o.subtitle !== "none" && <>
          <div className="bh sub-h"><span className="lbl">Teks subtitle</span>
            <span className="muted small">{subEdits.length ? `${subEdits.length} baris diubah` : "klik baris untuk memperbaiki"}</span>
          </div>
          {!lines ? <div className="ed-load small"><span className="spinner" style={{ width: 13, height: 13 }} />Memuat subtitle…</div>
            : !lines.length ? <div className="hint">Subtitle belum tersedia untuk klip ini.</div>
            : <div className="sublines">
              {lines.map((l, i) => {
                const edited = l.text.trim() !== l.orig;
                return (
                  <div key={`${l.start}-${i}`} className={`subline${edited ? " edited" : ""}`}>
                    <span className="tc">{t2(l.start - c.start < 0 ? 0 : l.start - c.start)}</span>
                    <input value={l.text} onChange={(e) => setLine(i, e.target.value)} maxLength={300}
                      aria-label={`Baris subtitle ${i + 1}`} spellCheck={false} />
                    {edited
                      ? <button className="iconbtn" title={`Kembalikan: ${l.orig}`} onClick={() => setLine(i, l.orig)}><Icon name="retry" size={12} /></button>
                      : <span className="sl-pad" />}
                  </div>
                );
              })}
            </div>}
          <div className="hint">Perbaiki kata yang salah dengar. Jumlah kata sama → timing tetap; kosongkan baris untuk menghapusnya. Berlaku setelah render ulang.</div>
        </>}
      </div>

      <div className="ed-sec">
        <div className="bh"><span className="mono">LAYOUT</span></div>
        <Chips items={LAYOUTS} value={o.layout ?? "auto"} onChange={(v) => set("layout", v)} cols={3} />
      </div>

      {err && <div className="err">{err}</div>}
      {c.status === "error" && c.error && <div className="err">Render ulang gagal: {c.error}</div>}
      <div className="ed-foot">
        <button className="primary cta" disabled={busy} onClick={render}>
          {busy ? <><span className="spinner" style={{ width: 14, height: 14 }} />{c.status === "queued" ? "Menunggu antrean…" : "Merender ulang…"}</>
            : <><Icon name="retry" size={14} />Render ulang klip ini</>}
        </button>
        <div className="hint" style={{ textAlign: "center" }}>Transkrip dari cache · hanya bagian klip yang didownload · ±10–40 dtk</div>
      </div>
    </div>
  );
}
