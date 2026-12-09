"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, loadKey, saveKey, type Job, type Options, type Plan, type Probe } from "../lib/engine";
import { ClipModal, JobCard } from "../components/jobs";
import { Chips, HOOK_STYLES, Icon, OpeningPreview, SUB_STYLES, Section, Seg, StyleGallery, Swatches, ToggleRow, fmt } from "../components/ui";

const DEFAULT: Options = {
  duration: "30-60", count: 8, style: "auto", language: "id", transcript: "auto", hook_pos: "middle", subtitle: "bold_pop", sub_words: 0, polish: true, refine: true, ending: "fade",
  cover: true, hook: true, hook_style: "bar", accent: "lime", captions: true, sfx: true, music: false, music_volume: 0.2, active_speaker: true,
  layout: "auto", noise_reduction: false, keywords: "", quality: false, learn: true,
};

const STYLES = [["auto", "Otomatis"], ["funny", "Lucu"], ["educational", "Edukatif"],
  ["opinion", "Opini"], ["emotional", "Emosional"], ["motivation", "Motivasi"]];
const SUBS = SUB_STYLES;
const ACCENT_SUBS = new Set(["pill", "punch", "word_pop", "neon", "editorial"]);
const LAYOUTS = [["auto", "Auto"], ["split", "Split"], ["reaction", "Stream"], ["blur", "Blur"], ["crop", "Crop"], ["16:9", "16:9"]];
const LAYOUT_HINT: Record<string, string> = {
  auto: "Kamera ikut wajah, zoom di shot lebar, potong per pergantian kamera.",
  split: "Dua pembicara atas-bawah. Otomatis balik ke 1 wajah di shot close-up.",
  reaction: "Untuk klip streaming game: facecam terdeteksi otomatis → di atas, gameplay di bawah. Tanpa facecam, ikut Auto.",
  blur: "Video utuh di tengah dengan background blur.",
  crop: "Potong bagian tengah 9:16.",
  "16:9": "Video utuh dengan bar hitam atas-bawah.",
};
const ENDINGS = [["fade", "Fade hitam"], ["soft", "Halus"], ["cut", "Potong"]];
const ENDING_HINT: Record<string, string> = {
  fade: "Ada jeda napas setelah kalimat terakhir, lalu gambar & suara memudar ke hitam.",
  soft: "Hanya suara yang memudar, gambar tetap. Enak untuk klip yang di-loop TikTok.",
  cut: "Langsung berhenti setelah kalimat terakhir.",
};
const HOOK_HINT: Record<string, string> = {
  bar: "Garis warna di kiri, judul 2 baris: putih + warna aksen. Teks meluncur dari balik garis.",
  highlight: "Baris kedua di atas blok warna aksen yang tersapu dari kiri.",
  tape: "Tiap baris di pita warna yang miring bergantian, menghentak masuk.",
  stamp: "Cap merah miring, huruf kapital tegas. Cocok untuk drama/kontroversi.",
  ticker: "Label kecil + band warna selebar layar yang meluncur dari kanan, gaya berita.",
  neon: "Teks bercahaya warna aksen dengan efek kedip menyala.",
  serif: "Serif miring gaya editorial, garis tipis tumbuh di bawah. Cocok untuk kutipan.",
  sticker: "Label putih teks gelap, sedikit miring dengan bayangan.",
  box: "Kotak gelap di atas layar, huruf kapital, efek pop.",
};
const HOOK_POS = [["middle", "Tengah"], ["top", "Atas"]];
const LANGS = [["id", "Indonesia"], ["en", "Inggris"], ["mixed", "Campuran"]];
const PRESETS = [["15-30", "15–30s"], ["30-60", "30–60s"], ["60-90", "60–90s"], ["custom", "Custom"]];
const WORDS = [["0", "Auto"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"], ["5", "5"], ["6", "6"]];
const label = (items: string[][], v: string) => items.find(([k]) => k === v)?.[1] ?? v;

const STORE = "clipper_settings_v1";
type Saved = { opt: Partial<Options>; clipMode: "auto" | "manual"; preset: string; custom: { min: number; max: number } };

export default function Home() {
  // ---- engine & API key ----
  const [ready, setReady] = useState(false);
  const [hasKey, setHasKey] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [keyInput, setKeyInput] = useState("");
  const [keyErr, setKeyErr] = useState("");
  const [keyBusy, setKeyBusy] = useState(false);

  // ---- input & opsi ----
  const [url, setUrl] = useState("");
  const [probe, setProbe] = useState<Probe | null>(null);
  const [opt, setOpt] = useState<Options>(DEFAULT);
  const [clipMode, setClipMode] = useState<"auto" | "manual">("auto");
  const [preset, setPreset] = useState("30-60");
  const [custom, setCustom] = useState({ min: 40, max: 50 });
  const [plan, setPlan] = useState<Plan | null>(null);
  const [countTouched, setCountTouched] = useState(false);
  const [est, setEst] = useState<Probe["estimate"] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [openSect, setOpenSect] = useState<Set<string>>(new Set(["klip"]));
  const [loaded, setLoaded] = useState(false);
  const set = <K extends keyof Options>(k: K, v: Options[K]) => setOpt((o) => ({ ...o, [k]: v }));
  const manualDuration = preset === "custom" ? `${custom.min}-${custom.max}` : preset;

  // ---- hasil ----
  const [jobs, setJobs] = useState<Job[]>([]);
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const [modal, setModal] = useState<{ job: string; index: number } | null>(null);
  const [music, setMusic] = useState<{ dir: string; tracks: string[] } | null>(null);

  // opsi terakhir diingat
  useEffect(() => {
    try {
      const s: Saved | null = JSON.parse(localStorage.getItem(STORE) || "null");
      if (s) {
        setOpt((o) => ({ ...o, ...s.opt }));
        if (s.clipMode) setClipMode(s.clipMode);
        if (s.preset) setPreset(s.preset);
        if (s.custom) setCustom(s.custom);
      }
    } catch { /* abaikan setting rusak */ }
    setLoaded(true);
  }, []);
  useEffect(() => {
    if (!loaded) return;
    const { count: _c, duration: _d, keywords: _k, ...keep } = opt;   // per-video, jangan diingat
    const s: Saved = { opt: keep, clipMode, preset, custom };
    localStorage.setItem(STORE, JSON.stringify(s));
  }, [opt, clipMode, preset, custom, loaded]);

  // tunggu engine siap, lalu sinkronkan API key dari Keychain
  useEffect(() => {
    let stop = false;
    (async () => {
      while (!stop) {
        try {
          const h = await api.health();
          if (!h.has_key) {
            const k = await loadKey();
            if (k) {
              try { await api.setKey(k); setHasKey(true); }
              catch (e) { setKeyErr((e as Error).message); setShowKey(true); }
            } else setShowKey(true);
          } else setHasKey(true);
          setReady(true);
          return;
        } catch { await new Promise((r) => setTimeout(r, 700)); }
      }
    })();
    return () => { stop = true; };
  }, []);

  const refresh = useCallback(() => api.jobs().then(setJobs).catch(() => {}), []);
  useEffect(() => {
    if (!ready) return;
    refresh();
    const t = setInterval(refresh, 1500);
    return () => clearInterval(t);
  }, [ready, refresh]);

  const loadMusic = useCallback(() => { api.music().then(setMusic).catch(() => {}); }, []);
  useEffect(() => { if (ready) loadMusic(); }, [ready, loadMusic]);
  useEffect(() => { if (opt.music) loadMusic(); }, [opt.music, loadMusic]);

  // rekomendasi / jumlah klip saat video, mode, atau durasi manual berubah
  useEffect(() => {
    if (!probe) { setPlan(null); return; }
    const t = setTimeout(() => {
      api.plan(probe.duration, clipMode === "auto" ? null : manualDuration, opt).then((p) => {
        setPlan(p);
        setCountTouched(false);
        setOpt((o) => ({ ...o, duration: p.duration, count: p.count }));
      }).catch(() => {});
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [probe?.id, probe?.duration, clipMode, manualDuration]);

  // estimasi biaya & waktu
  useEffect(() => {
    if (!probe) { setEst(null); return; }
    const t = setTimeout(() => api.plan(probe.duration, opt.duration, opt, !!probe.captions?.available)
      .then((p) => setEst(p.estimate ?? null)).catch(() => {}), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [probe?.id, opt.duration, opt.count, opt.quality, opt.polish, opt.refine, opt.subtitle, opt.cover, opt.hook, opt.captions, opt.transcript]);

  const setCount = (n: number) => { set("count", Math.max(1, Math.min(30, n))); setCountTouched(true); };
  const toggleSect = (k: string) => setOpenSect((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  async function doProbe() {
    if (!url.trim()) return;
    setErr(""); setBusy(true); setProbe(null);
    try { setProbe(await api.probe(url.trim(), opt)); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  }

  async function start() {
    if (!probe) return;
    setErr(""); setStarting(true);
    try {
      const j = await api.createJob(url.trim(), { ...opt, subtitle: opt.subtitle === "none" ? null : opt.subtitle });
      setToggled((t) => ({ ...t, [j.id]: true }));
      setProbe(null); setUrl(""); refresh();
    } catch (e) { setErr((e as Error).message); }
    setStarting(false);
  }

  // ---- ringkasan per bagian opsi ----
  const sum = useMemo(() => ({
    klip: (plan ? `${opt.count} klip · ${plan.min}–${plan.max} dtk` : clipMode === "auto" ? "Rekomendasi otomatis" : `Manual · ${manualDuration} dtk`)
      + ` · ${label(STYLES, opt.style)} · ${label(LANGS, opt.language)}`,
    tampilan: label(LAYOUTS, opt.layout) + ((opt.layout === "auto" || opt.layout === "split") && opt.active_speaker ? " · ikuti pembicara" : "")
      + ` · penutup ${label(ENDINGS, opt.ending).toLowerCase()}`,
    subtitle: opt.subtitle === "none" ? "Tanpa subtitle"
      : `${label(SUBS, opt.subtitle ?? "none")} · ${opt.sub_words ? `${opt.sub_words} kata` : "kata auto"}${opt.polish ? " · koreksi AI" : ""}`,
    cover: [opt.cover && "Cover", opt.hook && `Opening ${label(HOOK_STYLES, opt.hook_style).toLowerCase()}`, opt.captions && "Caption"].filter(Boolean).join(" · ") || "Semua mati",
    audio: ["−14 LUFS", opt.noise_reduction && "noise reduction", opt.sfx && "SFX",
      opt.music && `musik ${Math.round(opt.music_volume * 100)}%`].filter(Boolean).join(" · "),
    ai: (opt.transcript === "whisper" ? "Whisper" : "Caption YouTube") + " · " + (opt.quality ? "Mode Kualitas" : "Standar") + (opt.learn ? " · belajar dari views" : ""),
  }), [opt, plan, clipMode, manualDuration]);

  const modalJob = modal ? jobs.find((j) => j.id === modal.job) : undefined;

  if (!ready) return <div className="boot"><div className="spinner" /><div>Menyalakan engine</div></div>;

  const cta = !hasKey ? { text: "Isi API key dulu", act: () => setShowKey(true), dis: false }
    : !probe ? { text: busy ? "Membaca video…" : "Scan link dulu", act: () => {}, dis: true }
    : { text: starting ? "Memulai…" : `Buat ${opt.count} klip`, act: start, dis: starting };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><span className="mark" aria-hidden="true" /><span className="word">CLIPPER</span></div>
        <div className="right">
          <span className="status"><span className="dot" />ENGINE</span>
          <button className="keybtn" onClick={() => setShowKey(true)}>
            <span className={`dot ${hasKey ? "" : "off"}`} />{hasKey ? "OpenAI key" : "Set OpenAI key"}
          </button>
        </div>
      </header>

      <div className="body">
        <main className="main">
          <section className="intake">
            <div className="urlbar">
              <div className="field">
                <span className="src">YOUTUBE</span>
                <input placeholder="Tempel link video…" value={url} autoFocus
                  onChange={(e) => setUrl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && doProbe()} />
              </div>
              <button className="primary" disabled={!url.trim() || busy} onClick={doProbe}>
                {busy ? <><span className="spinner" style={{ width: 13, height: 13 }} />Membaca</> : <>Scan<kbd>↵</kbd></>}
              </button>
            </div>
            {err && <div className="err">{err}</div>}
            {probe && (
              <div className="probe">
                {probe.thumbnail ? <img src={probe.thumbnail} alt="" /> : <div />}
                <div style={{ minWidth: 0 }}>
                  <div className="lbl" style={{ marginBottom: 4 }}>{probe.channel}</div>
                  <div className="ptitle">{probe.title}</div>
                  <div className="facts">
                    <div><span className="lbl">Durasi</span><b className="tc">{fmt(probe.duration)}</b></div>
                    <div><span className="lbl">Rencana</span><b className="tc">{plan ? `${opt.count} × ${plan.min}–${plan.max}s` : "—"}</b></div>
                    <div><span className="lbl">Transkrip</span>
                      {probe.captions?.available && opt.transcript !== "whisper"
                        ? <b className="ok" title="Diambil dari caption YouTube: gratis & instan">Caption YouTube{probe.captions.kind === "manual" ? " · manual" : ""}</b>
                        : <b className="warn" title="Hanya audio yang didownload untuk Whisper">Whisper{probe.captions?.available ? " (dipilih)" : " · tanpa caption"}</b>}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </section>

          {jobs.length === 0 && !probe && (
            <div className="slate">
              <h1 className="display">Satu video panjang.<br /><em>Sepuluh klip</em> siap posting.</h1>
              <p>Clipper membaca transkrip, memilih momen terkuat, lalu memotongnya jadi 9:16 lengkap dengan opening title, subtitle, dan caption. Hanya bagian yang dipakai yang didownload.</p>
              <ol className="ruler">
                <li><span className="tc">00:00</span><b>Tempel link</b><span className="d">Video YouTube publik, lalu Scan.</span></li>
                <li><span className="tc">00:05</span><b>Atur di Inspector</b><span className="d">Jumlah &amp; durasi sudah direkomendasikan.</span></li>
                <li><span className="tc">±03:00</span><b>Edit &amp; ekspor</b><span className="d">Geser rentang, ganti hook, render ulang per klip.</span></li>
              </ol>
            </div>
          )}

          {jobs.length > 0 && <div className="sechead"><span className="lbl" style={{ color: "var(--ink)" }}>Hasil</span><span className="lbl">{jobs.length} video</span></div>}
          {jobs.map((j, i) => (
            <JobCard key={j.id} job={j}
              open={toggled[j.id] ?? i === 0}
              onToggle={() => setToggled((t) => ({ ...t, [j.id]: !(t[j.id] ?? i === 0) }))}
              onRetry={() => api.retry(j.id).then(refresh).catch((e) => setErr((e as Error).message))}
              onOpenClip={(index) => setModal({ job: j.id, index })} />
          ))}
        </main>

        <aside className="panel">
          <div className="scroll">
            <Section title="Klip" summary={sum.klip} open={openSect.has("klip")} onToggle={() => toggleSect("klip")}>
              <div>
                <div className="field-l">Durasi &amp; jumlah</div>
                <Seg items={[["auto", "Rekomendasi"], ["manual", "Manual"]]} value={clipMode} onChange={setClipMode} />
              </div>
              {clipMode === "manual" && (
                <div>
                  <div className="field-l">Durasi per klip</div>
                  <Chips items={PRESETS} value={preset} onChange={setPreset} cols={4} />
                  {preset === "custom" && (
                    <div className="range">
                      <input type="number" min={10} max={180} value={custom.min}
                        onChange={(e) => setCustom((c) => ({ ...c, min: Number(e.target.value) || 10 }))} />
                      <span className="muted">–</span>
                      <input type="number" min={10} max={180} value={custom.max}
                        onChange={(e) => setCustom((c) => ({ ...c, max: Number(e.target.value) || 15 }))} />
                      <span className="muted small">detik</span>
                    </div>
                  )}
                </div>
              )}
              <div className="plan">
                {plan ? <><b>{plan.count} klip × {plan.min}–{plan.max} detik</b><div className="small">{plan.note}</div></>
                  : <div className="small">{clipMode === "auto"
                    ? "Scan link dulu. Jumlah & durasi klip direkomendasikan dari panjang videonya."
                    : "Scan link dulu. Jumlah klip dihitung dari durasi yang kamu pilih."}</div>}
              </div>
              <div>
                <div className="field-l">Jumlah klip <span className="muted">bebas diubah · maks 30</span></div>
                <div className="countrow">
                  <div className="stepper">
                    <button onClick={() => setCount(opt.count - 1)} aria-label="Kurangi">−</button>
                    <span>{opt.count}</span>
                    <button onClick={() => setCount(opt.count + 1)} aria-label="Tambah">+</button>
                  </div>
                  {plan && countTouched && opt.count !== plan.count && (
                    <button className="link" onClick={() => { set("count", plan.count); setCountTouched(false); }}>pakai saran ({plan.count})</button>
                  )}
                </div>
              </div>
              <ToggleRow title="Rapikan awal & akhir (AI)" on={opt.refine} onChange={(v) => set("refine", v)}
                hint="Klip dimulai di awal kalimat dan berakhir setelah punchline/jawaban, bukan menggantung." />
              <div><div className="field-l">Gaya konten</div><Chips items={STYLES} value={opt.style} onChange={(v) => set("style", v)} cols={3} /></div>
              <div><div className="field-l">Bahasa audio</div><Seg items={LANGS} value={opt.language} onChange={(v) => set("language", v as Options["language"])} /></div>
              <div>
                <div className="field-l">Kata kunci fokus <span className="muted">opsional</span></div>
                <input placeholder="mis. horor, Patricia, penuaan" value={opt.keywords} onChange={(e) => set("keywords", e.target.value)} />
              </div>
            </Section>

            <Section title="Tampilan video" summary={sum.tampilan} open={openSect.has("tampilan")} onToggle={() => toggleSect("tampilan")}>
              <div>
                <Chips items={LAYOUTS} value={opt.layout} onChange={(v) => set("layout", v)} cols={3} />
                <div className="hint">{LAYOUT_HINT[opt.layout]}</div>
              </div>
              <div>
                <div className="field-l">Penutup klip</div>
                <Seg items={ENDINGS} value={opt.ending} onChange={(v) => set("ending", v as Options["ending"])} />
                <div className="hint">{ENDING_HINT[opt.ending]}</div>
              </div>
              {(opt.layout === "auto" || opt.layout === "split") && (
                <ToggleRow title="Ikuti yang bicara" beta on={opt.active_speaker} onChange={(v) => set("active_speaker", v)}
                  hint="Kalau ada 2 orang di satu shot, kamera pindah ke yang mulutnya bergerak." />
              )}
            </Section>

            <Section title="Subtitle" summary={sum.subtitle} open={openSect.has("subtitle")} onToggle={() => toggleSect("subtitle")}>
              <StyleGallery kind="sub" value={opt.subtitle ?? "none"} accent={opt.accent} onChange={(v) => set("subtitle", v)} />
              {opt.subtitle && ACCENT_SUBS.has(opt.subtitle) && (
                <div><div className="field-l">Warna sorotan <span className="muted">sama dengan opening title</span></div>
                  <Swatches value={opt.accent} onChange={(v) => set("accent", v)} /></div>
              )}
              {opt.subtitle !== "none" && <>
                <div><div className="field-l">Kata per baris</div><Seg items={WORDS} value={String(opt.sub_words)} onChange={(v) => set("sub_words", Number(v))} /></div>
                <ToggleRow title="Koreksi ejaan (AI)" on={opt.polish} onChange={(v) => set("polish", v)}
                  hint="Benerin istilah Inggris & nama yang salah tulis, mis. “kos rekod” → “course record”." />
              </>}
            </Section>

            <Section title="Cover & caption" summary={sum.cover} open={openSect.has("cover")} onToggle={() => toggleSect("cover")}>
              <ToggleRow title="Cover di awal" on={opt.cover} onChange={(v) => set("cover", v)}
                hint="0,5 detik pertama: frame terbaik + judul besar. Bisa dipilih jadi cover di TikTok/Shorts." />
              <ToggleRow title="Opening title" on={opt.hook} onChange={(v) => set("hook", v)}
                hint="Judul pemancing 2 baris yang dibuat AI, tampil ±3 detik di awal klip." />
              {opt.hook && <>
                <div className="op-row">
                  <OpeningPreview style={opt.hook_style} accent={opt.accent} pos={opt.hook_pos} />
                  <div style={{ display: "grid", gap: 10, minWidth: 0, alignContent: "start" }}>
                    <div className="field-l" style={{ marginBottom: -4 }}>{HOOK_STYLES.find(([k]) => k === opt.hook_style)?.[1]}</div>
                    <div className="hint" style={{ marginTop: 0 }}>{HOOK_HINT[opt.hook_style]}</div>
                    {!["box", "stamp", "sticker"].includes(opt.hook_style) && <Swatches value={opt.accent} onChange={(v) => set("accent", v)} />}
                    {opt.hook_style !== "box" && <Seg items={HOOK_POS} value={opt.hook_pos} onChange={(v) => set("hook_pos", v as Options["hook_pos"])} />}
                  </div>
                </div>
                <StyleGallery kind="hook" value={opt.hook_style} accent={opt.accent} onChange={(v) => set("hook_style", v)} />
              </>}
              <ToggleRow title="Caption otomatis" on={opt.captions} onChange={(v) => set("captions", v)}
                hint="TikTok (caption + hashtag) & YouTube Shorts (judul, deskripsi, tag)." />
            </Section>

            <Section title="Audio" summary={sum.audio} open={openSect.has("audio")} onToggle={() => toggleSect("audio")}>
              <ToggleRow title="Noise reduction" on={opt.noise_reduction} onChange={(v) => set("noise_reduction", v)}
                hint="Redam desis dan dengung ringan." />
              <ToggleRow title="Efek suara" on={opt.sfx} onChange={(v) => set("sfx", v)}
                hint="“Whoosh” saat cover berganti, “swipe”/“pop” saat opening title muncul." />
              <ToggleRow title="Musik latar" on={opt.music} onChange={(v) => set("music", v)}
                hint={music ? (music.tracks.length ? `${music.tracks.length} lagu di folder musik · otomatis mengecil saat ada yang bicara`
                  : "Folder musik masih kosong. Isi dengan musik bebas royalti milikmu.") : "…"} />
              {opt.music && <>
                <div className="volrow">
                  <span className="muted small">Volume</span>
                  <input type="range" min={5} max={60} value={Math.round(opt.music_volume * 100)}
                    onChange={(e) => set("music_volume", Number(e.target.value) / 100)} />
                  <span className="muted small" style={{ width: 32, textAlign: "right" }}>{Math.round(opt.music_volume * 100)}%</span>
                </div>
                <button className="link" style={{ alignSelf: "flex-start" }}
                  onClick={() => api.openMusic().then(() => setTimeout(loadMusic, 3000))}>
                  <Icon name="folder" size={13} />buka folder musik</button>
              </>}
            </Section>

            <Section title="AI" summary={sum.ai} open={openSect.has("ai")} onToggle={() => toggleSect("ai")}>
              <ToggleRow title="Pakai caption YouTube" on={opt.transcript !== "whisper"} onChange={(v) => set("transcript", v ? "auto" : "whisper")}
                hint="Transkrip diambil dari caption YouTube (gratis, beberapa detik). Whisper hanya dipakai kalau caption tidak ada. Matikan kalau caption videonya jelek." />
              <ToggleRow title="Mode Kualitas" on={opt.quality} onChange={(v) => set("quality", v)}
                hint="Model besar menilai ulang kandidat momen. Lebih akurat, biaya lebih tinggi." />
              <ToggleRow title="Belajar dari performa" on={opt.learn} onChange={(v) => set("learn", v)}
                hint="Pakai data views klip sebelumnya sebagai contoh. Aktif setelah 6 klip punya data views." />
            </Section>
          </div>

          <div className="foot">
            <div className="est">
              <span>Biaya<b>{est ? `$${est.cost_usd.toFixed(2)}` : "—"}</b></span>
              <span>Waktu<b>{est ? `±${est.minutes} mnt` : "—"}</b></span>
            </div>
            <button className="primary cta" disabled={cta.dis} onClick={cta.act}>
              {cta.text}
            </button>
          </div>
        </aside>
      </div>

      {modal && modalJob && modalJob.clips[modal.index] && (
        <ClipModal job={modalJob} index={modal.index} onClose={() => setModal(null)}
          onIndex={(index) => setModal({ job: modalJob.id, index })} />
      )}

      {showKey && (
        <div className="modal" onClick={() => setShowKey(false)}>
          <div className="card dialog" onClick={(e) => e.stopPropagation()}>
            <h3>OpenAI API key</h3>
            <div className="muted small">Disimpan aman di perangkat ini (Keychain / Credential Manager) dan hanya dikirim ke OpenAI. Key OpenAI diawali <b>sk-</b>.</div>
            <input type="password" placeholder="sk-proj-…" value={keyInput} autoFocus
              onChange={(e) => { setKeyInput(e.target.value); setKeyErr(""); }} />
            {keyErr && <div className="err">{keyErr}</div>}
            <button className="primary" disabled={!keyInput.trim() || keyBusy} onClick={async () => {
              setKeyBusy(true); setKeyErr("");
              try { await saveKey(keyInput.trim()); setHasKey(true); setShowKey(false); setKeyInput(""); }
              catch (e) { setKeyErr((e as Error).message); }
              setKeyBusy(false);
            }}>{keyBusy ? "Memeriksa…" : "Simpan"}</button>
          </div>
        </div>
      )}
    </div>
  );
}
