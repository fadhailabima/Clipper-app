export const ENGINE = "http://127.0.0.1:8765";

export type Options = {
  duration: string;           // "min-max" detik
  count: number;
  style: string;
  language: "id" | "en" | "mixed";
  subtitle: string | null;
  sub_words: number;          // 0 = ikut gaya
  polish: boolean;            // koreksi ejaan subtitle (AI)
  refine: boolean;            // AI merapikan awal & akhir klip
  ending: "fade" | "soft" | "cut";   // penutup klip
  cover: boolean;             // cover frame terbaik + judul di awal klip
  hook: boolean;              // opening title di detik-detik awal
  hook_style: "bar" | "highlight" | "box";   // gaya opening title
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
  plan: (duration_sec: number, duration: string | null, options: Options) =>
    req<Plan>("/plan", { duration_sec, duration, options }),
  jobs: () => req<Job[]>("/jobs"),
  retry: (id: string) => req<Job>(`/jobs/${id}/retry`, {}),
  setViews: (job: string, idx: number, views: number) =>
    req<Clip>(`/jobs/${job}/clips/${idx}/performance`, { views }),
  reveal: (path: string) => req("/reveal", { path }),
  music: () => req<{ dir: string; tracks: string[] }>("/music"),
  openMusic: () => req("/music/open", {}),
  media: (p: string) => `${ENGINE}/media/${p}`,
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
