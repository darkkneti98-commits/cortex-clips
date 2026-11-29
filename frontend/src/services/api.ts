// Cliente da API local. O token é injetado no index.html pelo backend.
declare global {
  interface Window { __DME_TOKEN__?: string }
}

function token(): string {
  const t = window.__DME_TOKEN__;
  if (t && !t.startsWith("%%")) return t;
  return (import.meta as any).env?.VITE_DME_TOKEN || "";
}

export class ApiError extends Error {}

async function req<T>(method: string, url: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = { "X-DME-Token": token() };
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  const r = await fetch(url, {
    method, headers,
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
  });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* */ }
    throw new ApiError(msg || `Erro ${r.status}`);
  }
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("json") ? r.json() : (r.blob() as unknown)) as T;
}

export const api = {
  get: <T,>(u: string) => req<T>("GET", u),
  post: <T,>(u: string, b?: unknown) => req<T>("POST", u, b ?? {}),
  put: <T,>(u: string, b?: unknown) => req<T>("PUT", u, b ?? {}),
  patch: <T,>(u: string, b?: unknown) => req<T>("PATCH", u, b ?? {}),
  del: <T,>(u: string) => req<T>("DELETE", u),
  form: <T,>(u: string, f: FormData) => req<T>("POST", u, f, true),
  blob: (u: string, b: unknown) => req<Blob>("POST", u, b),
  token,
};

/** Upload com progresso (XHR). */
export function uploadWithProgress(url: string, form: FormData, onProgress: (f: number) => void): Promise<any> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    x.setRequestHeader("X-DME-Token", token());
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => (x.status < 300 ? resolve(JSON.parse(x.responseText)) : reject(new ApiError(x.responseText)));
    x.onerror = () => reject(new ApiError("Falha de rede"));
    x.send(form);
  });
}

// ---------- tipos ----------
export type Mode = "manual" | "semi" | "auto";
export interface Profile {
  id: number; name: string; username: string; niche: string; category: string; color_primary: string; color_bg: string;
  logo_url: string | null; posts_per_day: number; preferred_hours: number[]; networks: string[]; strategy: string;
  language: string; mode: Mode; pipeline: Record<string, boolean>; clip_durations: number[];
  default_template_id: number | null; active: boolean; stats: Record<string, number>;
}
export interface Video {
  id: number; profile_id: number; filename: string; size: number; duration: number; width: number; height: number;
  fps: number; has_audio: boolean; aspect: number; thumb: string | null; status: string; error: string | null;
  scenes: number; has_transcript: boolean; has_cover?: boolean; batch?: string; used?: boolean; transcript_error?: string; clips: number; created_at: string;
}
export interface Content {
  id: number; platform: string; title: string; description: string; hashtags: string[]; keywords: string[]; cta: string;
  cover_text: string; pinned_comment: string; source: string; approved: boolean;
}
export interface Clip {
  id: number; video_id: number; profile_id: number; start: number; end: number; duration: number; score: number;
  reason: string; headline: string; template_id: number | null; overrides: Record<string, any>; status: string;
  progress: number; error: string | null; thumb: string | null; video_thumb: string | null; video_name: string;
  output_url: string | null; contents?: Content[]; rendered_at: string | null; batch?: string;
}
export interface Template { id: number; profile_id: number | null; name: string; layout: string; params: Record<string, any> }
export interface Account {
  id: number; profile_id: number; platform: string; display_name: string; external_id: string; publish_mode: string;
  status: string; last_error: string | null; has_credentials: boolean; extra: Record<string, any>;
  choices: { id: string; name: string }[];
}
export interface Post {
  id: number; clip_id: number; profile_id: number; account_id: number | null; platform: string; scheduled_at: string;
  status: string; attempts: number; external_id: string | null; url: string | null; error: string | null;
  export_path: string | null; slot_basis: string | null; published_at: string | null; clip_thumb: string | null;
  clip_headline: string; clip_duration: number | null; next_attempt_at: string | null;
  needs_tiktok_review?: boolean; tiktok?: Record<string, any> | null;
}
export interface PlatformInfo {
  platform: string; label: string; api: boolean; app_key: string; needs: string[]; app_configured: boolean; relay?: boolean;
  app_preview: Record<string, string>; redirect_uri: string | null; notes: string; daily_limit: number | null;
}
export interface ConsoleMsg { id: number; ts: number; level: string; source: string; msg: string }

export const PLATFORM_LABEL: Record<string, string> = {
  instagram: "Instagram", facebook: "Facebook", facebook_story: "Facebook Stories", youtube: "YouTube", tiktok: "TikTok", pinterest: "Pinterest",
  threads: "Threads", x: "X", kwai: "Kwai",
};
export const PLATFORM_COLOR: Record<string, string> = {
  instagram: "#ff4fa3", facebook: "#4c8dff", facebook_story: "#8fb4ff", youtube: "#ff3b3b", tiktok: "#22e4ff", pinterest: "#e60023",
  threads: "#cfcfcf", x: "#e7e7e7", kwai: "#ff8a00",
};
export const NICHES = ["Desenhos e entretenimento", "Humor e memes", "Curiosidades", "Filmes e séries", "Futebol",
  "Motivação", "Histórias", "Tecnologia", "Notícias", "Cortes de podcasts", "Educação"];

export const fmtDur = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
export const fmtNum = (n: number) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "K" : String(n);
export const fmtDate = (iso: string | null) => iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—";
