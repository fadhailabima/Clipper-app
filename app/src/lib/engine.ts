export const ENGINE = "http://127.0.0.1:8765";

export type Options = {
  duration: string;           // "min-max" detik
  count: number;
  style: string;
  language: "id" | "en" | "mixed";
  transcript: "auto" | "whisper";   // auto = caption YouTube dulu, Whisper kalau tidak ada
  subtitle: string | null;
  sub_words: number;          // 0 = ikut gaya
  polish: boolean;            // koreksi ejaan subtitle (AI)
  refine: boolean;            // AI merapikan awal & akhir klip
  ending: "fade" | "soft" | "cut";   // penutup klip
  cover: boolean;             // cover frame terbaik + judul di awal klip
  hook: boolean;              // opening title di detik-detik awal
  hook_style: string;         // gaya opening title (lihat HOOK_STYLES di ui.tsx)
  hook_pos: "middle" | "top";
  accent: string;             // warna aksen: lime|yellow|cyan|pink|orange
  captions: boolean;          // caption TikTok + YouTube Shorts
  sfx: boolean;
  music: boolean;             // musik latar dari folder musik
  music_volume: number;
  active_speaker: boolean;    // (beta)
  layout: string;
  noise_reduction: boolean;
  keywords: string;
  quality: boolean;
  learn: boolean;
};

export type Clip = {
  start: number; end: number; title: string; hook: string; score: number; reason: string;
  file: string; thumb: string; dir: string; views?: number; fixes?: number; cover?: string; ending?: string;
  social?: Social; track?: { speaker_switches?: number };
  cover_text?: string; hook_text?: string;
  status?: "queued" | "rendering" | "done" | "error"; error?: string | null; rev?: number;
  edit?: Partial<Options>;
};

export type SubEdit = { start: number; end: number; text: string };
export type SubLine = SubEdit & { orig: string };
export type ClipEdit = Partial<Options> & { start?: number; end?: number; hook_text?: string; cover_text?: string; sub_edits?: SubEdit[] };

export type Window = {
  start: number; end: number; duration: number; source: string;
  words: { w: string; s: number; e: number }[];
  options: Options;
};

export type Job = {
  id: string; url: string; status: "queued" | "running" | "done" | "error";
  stage: string; progress: number; message: string; options: Options;
  meta: { title?: string; duration?: number; thumbnail?: string };
  clips: Clip[]; created_at: number;
};

export type Probe = {
  id: string; title: string; duration: number; thumbnail: string; channel: string;
  estimate: { cost_usd: number; minutes: number };
  plan: Plan;
  captions?: { available: boolean; kind: "manual" | "auto" | null; track: string | null };
};

export type Social = {
  cover_text: string; hook_text: string;
  tiktok: { caption: string; hashtags: string[]; full: string };
  youtube: { title: string; description: string; tags: string[] };
};

export type Plan = {
  mode: "auto" | "manual"; count: number; duration: string; min: number; max: number; note: string;
  estimate?: { cost_usd: number; minutes: number };
};

async function req<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(ENGINE + path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(e.detail || `HTTP ${r.status}`);
  }
  return r.json();
}

export const api = {
  health: () => req<{ ok: boolean; has_key: boolean; data_dir: string }>("/health"),
  setKey: (k: string) => req<{ has_key: boolean }>("/config", { openai_api_key: k }),
  probe: (url: string, options: Options) => req<Probe>("/probe", { url, options }),
  createJob: (url: string, options: Options) => req<Job>("/jobs", { url, options }),
  plan: (duration_sec: number, duration: string | null, options: Options, has_captions = false) =>
    req<Plan>("/plan", { duration_sec, duration, options, has_captions }),
  jobs: () => req<Job[]>("/jobs"),
  retry: (id: string) => req<Job>(`/jobs/${id}/retry`, {}),
  setViews: (job: string, idx: number, views: number) =>
    req<Clip>(`/jobs/${job}/clips/${idx}/performance`, { views }),
  reveal: (path: string) => req("/reveal", { path }),
  music: () => req<{ dir: string; tracks: string[] }>("/music"),
  openMusic: () => req("/music/open", {}),
  media: (p: string, rev?: number) => `${ENGINE}/media/${p}${rev ? `?v=${rev}` : ""}`,
  renderClip: (job: string, idx: number, edit: ClipEdit) => req<Clip>(`/jobs/${job}/clips/${idx}/render`, { edit }),
  clipWindow: (job: string, idx: number) => req<Window>(`/jobs/${job}/clips/${idx}/transcript`),
  clipSubtitles: (job: string, idx: number) =>
    req<{ lines: SubLine[]; extra: SubEdit[] }>(`/jobs/${job}/clips/${idx}/subtitles`),
  suggest: (job: string, idx: number, start: number, end: number, variant: number) =>
    req<{ hook_text: string; cover_text: string }>(`/jobs/${job}/clips/${idx}/suggest`, { start, end, variant }),
};

// ---- API key: Keychain via Tauri, fallback localStorage saat dev di browser ----
const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function loadKey(): Promise<string | null> {
  if (inTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<string | null>("get_api_key");
  }
  return localStorage.getItem("openai_key");
}

export async function saveKey(k: string) {
  await api.setKey(k); // validasi dulu di engine — key salah tidak disimpan
  if (inTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("set_api_key", { key: k });
  } else {
    localStorage.setItem("openai_key", k);
  }
}
