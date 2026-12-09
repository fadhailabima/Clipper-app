"use client";

import { useEffect, useState } from "react";
import { api, type Clip, type Job } from "../lib/engine";
import { ClipEditor } from "./editor";
import { CopyButton, Icon, fmt, fmtDate } from "./ui";

const STAGES = [
  { key: "download", name: "Download", lo: 0, hi: 0.25 },
  { key: "transcribe", name: "Transkrip", lo: 0.25, hi: 0.5 },
  { key: "select", name: "Pilih momen", lo: 0.5, hi: 0.6 },
  { key: "render", name: "Render", lo: 0.6, hi: 1 },
];

function Progress({ job }: { job: Job }) {
  const cur = Math.max(0, STAGES.findIndex((s) => s.key === job.stage));
  return (
    <div className="progress">
      <div className="stages">
        {STAGES.map((s, i) => {
          const p = i < cur ? 1 : i > cur ? 0 : Math.min(1, Math.max(0, (job.progress - s.lo) / (s.hi - s.lo)));
          return (
            <div key={s.key} className={`stage ${i < cur ? "done" : i === cur ? "cur" : ""}`}>
              <div className="track"><span style={{ width: `${p * 100}%` }} /></div>
              <div className="name">{i < cur ? "✓ " : ""}{s.name}</div>
            </div>
          );
        })}
      </div>
      <div className="pmsg">{job.status === "queued" ? "Menunggu antrean…" : job.message || " "}</div>
    </div>
  );
}

function ClipCard({ c, n, onOpen }: { c: Clip; n: number; onOpen: () => void }) {
  return (
    <button className="clip" onClick={onOpen} title={c.title}>
      <div className="thumb">
        <img src={api.media(c.cover || c.thumb, c.rev)} alt="" loading="lazy" />
        {(c.status === "queued" || c.status === "rendering") && (
          <div className="rerender"><span className="spinner" style={{ width: 16, height: 16 }} />{c.status === "queued" ? "Antre" : "Render ulang"}</div>
        )}
        <div className="ov"><Icon name="play" size={34} /></div>
        <span className="tbadge score">{String(n).padStart(2, "0")}</span>
        <span className="tbadge dur">{fmt(c.end - c.start)}</span>
      </div>
      {c.score != null && <div className="scorebar" title={`Skor AI ${c.score}/100`}><span style={{ width: `${Math.max(4, Math.min(100, c.score))}%` }} /></div>}
      <div className="ctitle">{c.title}</div>
      <div className="cmeta">
        <span>{fmt(c.start)}–{fmt(c.end)}</span>
        {c.score != null && <span>skor {c.score}</span>}
        {c.views != null && <span>{c.views.toLocaleString("id-ID")} views</span>}
      </div>
    </button>
  );
}

export function JobCard({ job, open, onToggle, onRetry, onOpenClip }: {
  job: Job; open: boolean; onToggle: () => void; onRetry: () => void; onOpenClip: (i: number) => void;
}) {
  const running = job.status === "running" || job.status === "queued";
  const thumb = job.meta?.thumbnail;
  const status = job.status === "done" ? <span className="badge ok">{job.clips.length} klip</span>
    : job.status === "error" ? <span className="badge bad">Gagal</span>
    : <span className="badge run">{job.status === "queued" ? "Antre" : "Memproses"}</span>;

  return (
    <div className="job">
      <div className={`jobhead ${thumb ? "" : "nothumb"}`}>
        {thumb && <img src={thumb} alt="" />}
        <div style={{ minWidth: 0 }}>
          <div className="jobtitle">{job.meta?.title || job.url}</div>
          <div className="jobmeta">
            {status}
            <span>{fmtDate(job.created_at)}</span>
            {job.meta?.duration ? <span>Sumber {fmt(job.meta.duration)}</span> : null}
          </div>
        </div>
        <div className="jobactions">
          {job.status === "done" && (
            <button className="ghost" onClick={() => api.reveal(job.id)}><Icon name="folder" size={14} />Folder</button>
          )}
          {job.status === "done" && (
            <button className="iconbtn" onClick={onToggle} aria-label={open ? "Tutup" : "Buka"}>
              <span className={`chev ${open ? "open" : ""}`} style={{ display: "flex" }}><Icon name="chevron" /></span>
            </button>
          )}
        </div>
      </div>

      {running && <Progress job={job} />}

      {job.status === "error" && (
        <div className="joberr">
          <div className="err" style={{ flex: 1 }}>{job.message}</div>
          <button onClick={onRetry}><Icon name="retry" size={14} />Coba lagi</button>
        </div>
      )}

      {job.status === "done" && !open && job.clips.length > 0 && (
        <button className="strip ghost" style={{ border: 0, padding: 0, justifyContent: "flex-start" }} onClick={onToggle}>
          {job.clips.slice(0, 10).map((c, i) => <img key={i} src={api.media(c.cover || c.thumb)} alt="" loading="lazy" />)}
        </button>
      )}

      {open && job.clips.length > 0 && (
        <div className="clips">
          {job.clips.map((c, i) => <ClipCard key={i} c={c} n={i + 1} onOpen={() => onOpenClip(i)} />)}
        </div>
      )}
    </div>
  );
}

export function ClipModal({ job, index, onClose, onIndex }: {
  job: Job; index: number; onClose: () => void; onIndex: (i: number) => void;
}) {
  const c = job.clips[index];
  const [tab, setTab] = useState<"info" | "edit">("info");
  const [views, setViews] = useState(c.views != null ? String(c.views) : "");
  const [saved, setSaved] = useState(false);
  useEffect(() => { setViews(c.views != null ? String(c.views) : ""); setSaved(false); }, [c]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (["INPUT", "TEXTAREA"].includes((e.target as HTMLElement)?.tagName)) return;
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight" && index < job.clips.length - 1) onIndex(index + 1);
      if (e.key === "ArrowLeft" && index > 0) onIndex(index - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, job.clips.length, onClose, onIndex]);

  const s = c.social;
  const yt = s ? `${s.youtube.title}\n\n${s.youtube.description}\n\n${s.youtube.tags.map((t) => `#${t.replace(/\s+/g, "")}`).join(" ")}` : "";

  return (
    <div className="modal" onClick={onClose}>
      <div className="card cm" onClick={(e) => e.stopPropagation()}>
        <video key={`${c.file}-${c.rev ?? 0}`} src={api.media(c.file, c.rev)} poster={api.media(c.cover || c.thumb, c.rev)} controls autoPlay />
        <div className="side">
          <button className="iconbtn close" onClick={onClose} aria-label="Tutup"><Icon name="x" /></button>
          <div>
            <div className="mono muted" style={{ marginBottom: 6 }}>KLIP {index + 1} / {job.clips.length}</div>
            <h2>{c.title}</h2>
          </div>
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === "info"} className={tab === "info" ? "on" : ""} onClick={() => setTab("info")}>Info & caption</button>
            <button role="tab" aria-selected={tab === "edit"} className={tab === "edit" ? "on" : ""} onClick={() => setTab("edit")}>
              <Icon name="scissors" size={13} />Edit klip</button>
          </div>
          {tab === "edit" ? <ClipEditor job={job} index={index} /> : <>
          <div className="metarow">
            {c.score != null && <span className="badge ok">Skor {c.score}</span>}
            <span className="badge">{fmt(c.end - c.start)}</span>
            <span className="badge">Sumber {fmt(c.start)}–{fmt(c.end)}</span>
            {c.fixes ? <span className="badge">{c.fixes} koreksi ejaan</span> : null}
            {c.track?.speaker_switches ? <span className="badge">{c.track.speaker_switches}× pindah pembicara</span> : null}
          </div>

          {(c.reason || c.ending) && (
            <div className="block">
              <div className="bh"><span className="mono">KENAPA DIPILIH AI</span></div>
              {c.reason && <p>{c.reason}</p>}
              {c.ending && <p className="muted small">Penutup: {c.ending}</p>}
            </div>
          )}

          {s && <>
            <div className="block">
              <div className="bh"><span className="mono">TIKTOK</span><CopyButton text={s.tiktok.full} label="Copy" /></div>
              <p>{s.tiktok.caption}</p>
              <div className="tags">{s.tiktok.hashtags.map((t) => `#${t}`).join(" ")}</div>
            </div>
            <div className="block">
              <div className="bh"><span className="mono">YOUTUBE SHORTS</span><CopyButton text={yt} label="Copy" /></div>
              <p><b>{s.youtube.title}</b></p>
              <p>{s.youtube.description}</p>
              <div className="tags">{s.youtube.tags.join(", ")}</div>
            </div>
          </>}

          <div>
            <div className="field-l">Views setelah diupload <span className="muted">untuk “Belajar dari performa”</span></div>
            <div className="viewsrow">
              <input type="number" min={0} placeholder="mis. 12000" value={views}
                onChange={(e) => { setViews(e.target.value); setSaved(false); }} />
              <button disabled={!views} onClick={async () => {
                await api.setViews(job.id, index, Number(views));
                c.views = Number(views);
                setSaved(true);
              }}>{saved ? <><Icon name="check" size={14} />Tersimpan</> : "Simpan"}</button>
            </div>
            <div className="hint">Isi di umur posting yang sama (mis. selalu setelah 7 hari) supaya perbandingannya adil.</div>
          </div>

          <div className="actions">
            <button onClick={() => api.reveal(`${job.id}/${c.dir}`)}><Icon name="folder" size={14} />Tampilkan di Finder</button>
          </div>
          </>}

          <div className="nav">
            <button className="ghost" disabled={index === 0} onClick={() => onIndex(index - 1)}><Icon name="left" size={14} />Sebelumnya</button>
            <span className="muted small">← → untuk pindah klip</span>
            <button className="ghost" disabled={index >= job.clips.length - 1} onClick={() => onIndex(index + 1)}>Berikutnya<Icon name="right" size={14} /></button>
          </div>
        </div>
      </div>
    </div>
  );
}
