import { createContext, lazy, ReactNode, Suspense, useContext, useEffect, useState } from "react";
import {
  BarChart3, Bot, CalendarDays, ChevronRight, Film, LayoutDashboard, Menu, Power, Scissors, Settings, Share2,
  Sparkles, Upload, Users, X,
} from "lucide-react";
import { api, Profile } from "./services/api";
import { Spinner, ToastProvider, usePoll, useToast } from "./components/ui";
// cada tela é carregada sob demanda (abre mais rápido)
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Profiles = lazy(() => import("./pages/Profiles"));
const Importer = lazy(() => import("./pages/Importer"));
const Library = lazy(() => import("./pages/Library"));
const Editor = lazy(() => import("./pages/Editor"));
const ContentPage = lazy(() => import("./pages/Content"));
const Schedule = lazy(() => import("./pages/Schedule"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Integrations = lazy(() => import("./pages/Integrations"));
const Automations = lazy(() => import("./pages/Automations"));
const SystemPage = lazy(() => import("./pages/System"));

export type Overview = {
  stages: Record<string, number>;
  attention: { level: "error" | "warn" | "info"; text: string; page: string }[];
  upcoming: any[];
  accounts: { id: number; profile_id: number; platform: string; name: string; mode: string; status: string }[];
};
type Ctx = {
  profiles: Profile[]; current: Profile | null; setCurrent: (id: number) => void; reloadProfiles: () => void;
  go: (t: string) => void; page: string; overview?: Overview; reloadOverview: () => void;
};
export const AppCtx = createContext<Ctx>({ profiles: [], current: null, setCurrent: () => {}, reloadProfiles: () => {}, go: () => {}, page: "dashboard", reloadOverview: () => {} });
export const useApp = () => useContext(AppCtx);

type NavItem = { id: string; label: string; icon: ReactNode; desc: string };
const I = 17;
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Visão geral", items: [
    { id: "dashboard", label: "Dashboard", icon: <LayoutDashboard size={I} />, desc: "Estado do sistema, pendências e próximas publicações." },
    { id: "perfis", label: "Meus perfis", icon: <Users size={I} />, desc: "Cada perfil tem biblioteca, templates, contas, agenda e métricas separados." },
  ] },
  { group: "Produção", items: [
    { id: "importar", label: "Importação", icon: <Upload size={I} />, desc: "Envie arquivos, pastas ou links diretos. Duplicados são detectados pelo conteúdo." },
    { id: "biblioteca", label: "Biblioteca de vídeos", icon: <Film size={I} />, desc: "Vídeos importados, separados por lote. Analise com IA ou use inteiros." },
    { id: "editor", label: "Editor de vídeos", icon: <Scissors size={I} />, desc: "Template, capa, legendas e renderização dos cortes em 9:16." },
    { id: "ia", label: "Inteligência artificial", icon: <Sparkles size={I} />, desc: "Aprove os vídeos prontos e ajuste títulos, legendas e hashtags." },
  ] },
  { group: "Publicação", items: [
    { id: "calendario", label: "Calendário", icon: <CalendarDays size={I} />, desc: "Agenda, fila de publicação e histórico com erros." },
    { id: "redes", label: "Redes sociais", icon: <Share2 size={I} />, desc: "Contas conectadas por API oficial ou em modo assistido." },
  ] },
  { group: "Resultados", items: [
    { id: "analytics", label: "Analytics", icon: <BarChart3 size={I} />, desc: "Métricas reais por perfil, plataforma, horário e duração." },
  ] },
  { group: "Sistema", items: [
    { id: "automacoes", label: "Automações", icon: <Bot size={I} />, desc: "Piloto automático por perfil, fila de processamento e parada de emergência." },
    { id: "config", label: "Configurações", icon: <Settings size={I} />, desc: "IA, processamento, backup e diagnóstico." },
  ] },
];
const ALL = NAV.flatMap((g) => g.items);
// ids antigos (v1) continuam funcionando
const ALIAS: Record<string, string> = { painel: "dashboard", conteudo: "ia", agenda: "calendario", inteligencia: "analytics",
  instagram: "analytics", integracoes: "redes", sistema: "config" };
const norm = (t: string) => { const x = ALIAS[t] || t; return ALL.some((i) => i.id === x) ? x : "dashboard"; };

// fluxo de trabalho: IMPORTAR → ANALISAR → CORTAR → RENDERIZAR → APROVAR → AGENDAR → PUBLICAR → RESULTADOS
const FLOW: { key: string; label: string; page: string; count: (s: Record<string, number>) => number; hint: string }[] = [
  { key: "import", label: "Importar", page: "importar", count: () => 0, hint: "Enviar vídeos" },
  { key: "analyze", label: "Analisar", page: "biblioteca", count: (s) => (s.new || 0) + (s.analyzing || 0), hint: "vídeos novos" },
  { key: "cut", label: "Editar", page: "editor", count: (s) => (s.suggested || 0) + (s.rendering || 0), hint: "cortes a renderizar" },
  { key: "approve", label: "Aprovar", page: "ia", count: (s) => (s.text_pending || 0) + (s.awaiting_approval || 0), hint: "aguardando você" },
  { key: "schedule", label: "Agendar", page: "calendario", count: (s) => s.scheduled || 0, hint: "na agenda" },
  { key: "publish", label: "Publicado", page: "calendario", count: (s) => s.published || 0, hint: "publicados" },
  { key: "results", label: "Resultados", page: "analytics", count: () => 0, hint: "métricas" },
];
const PAGE_STEP: Record<string, string> = { importar: "import", biblioteca: "analyze", editor: "cut", ia: "approve", calendario: "schedule", analytics: "results" };

function FlowBar({ page, stages, go }: { page: string; stages?: Record<string, number>; go: (p: string) => void }) {
  const cur = PAGE_STEP[page];
  return (
    <nav aria-label="Etapas do fluxo" className="flex items-center gap-1 overflow-x-auto px-4 pb-3 lg:px-6">
      {FLOW.map((f, i) => {
        const n = stages ? f.count(stages) : 0;
        const active = f.key === cur;
        return (
          <div key={f.key} className="flex shrink-0 items-center gap-1">
            <button onClick={() => go(f.page)} title={n ? `${n} ${f.hint}` : f.hint}
              className={`flex items-center gap-2 rounded-full border px-3 py-1 text-[12px] font-medium transition ${active ? "border-neon/60 bg-neon/10 text-neon" : "border-line text-ink2 hover:border-line2 hover:text-ink"}`}>
              <span className={`flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-semibold ${active ? "bg-neon text-black" : "bg-panel2 text-muted"}`}>{i + 1}</span>
              {f.label}
              {n > 0 && <span className={`rounded-full px-1.5 font-mono text-[10px] ${f.key === "approve" ? "bg-warn/15 text-warn" : "bg-white/5 text-ink2"}`}>{n}</span>}
            </button>
            {i < FLOW.length - 1 && <ChevronRight size={13} className="text-line2" />}
          </div>
        );
      })}
    </nav>
  );
}

function Shell() {
  const toast = useToast();
  const [page, setPage] = useState(() => { try { return norm(localStorage.getItem("dme-tab") || "dashboard"); } catch { return "dashboard"; } });
  const [drawer, setDrawer] = useState(false);
  const [profiles, reloadProfiles] = usePoll(() => api.get<Profile[]>("/api/profiles"), 0);
  const [currentId, setCurrentId] = useState<number | null>(() => { try { return Number(localStorage.getItem("dme-profile")) || null; } catch { return null; } });
  const [status, reloadStatus] = usePoll(() => api.get<any>("/api/system/status"), 6000);
  const list = profiles || [];
  const current = list.find((p) => p.id === currentId) || list[0] || null;
  const [overview, reloadOverview] = usePoll(() => api.get<Overview>(`/api/system/overview${current ? `?profile_id=${current.id}` : ""}`), 8000, [current?.id]);

  useEffect(() => { try { localStorage.setItem("dme-tab", page); } catch { /* */ } }, [page]);
  const setCurrent = (id: number) => { setCurrentId(id); try { localStorage.setItem("dme-profile", String(id)); } catch { /* */ } };
  const go = (t: string) => { setPage(norm(t)); setDrawer(false); window.scrollTo({ top: 0 }); };

  const kill = async () => {
    const active = !status?.kill_switch;
    if (active && !confirm("Interromper TODAS as automações (publicação, piloto automático e fila de renderização)?")) return;
    await api.post("/api/system/kill-switch", { active });
    toast(active ? "Automações interrompidas" : "Automações reativadas", active ? "err" : "ok");
    reloadStatus(); reloadOverview();
  };

  const item = ALL.find((i) => i.id === page)!;
  const view = (() => {
    switch (page) {
      case "perfis": return <Profiles />;
      case "importar": return <Importer />;
      case "biblioteca": return <Library />;
      case "editor": return <Editor />;
      case "ia": return <ContentPage />;
      case "calendario": return <Schedule />;
      case "redes": return <Integrations />;
      case "analytics": return <Analytics />;
      case "automacoes": return <Automations />;
      case "config": return <SystemPage />;
      default: return <Dashboard />;
    }
  })();
  const badge = (id: string) => {
    const s = overview?.stages;
    if (!s) return 0;
    return id === "ia" ? (s.text_pending || 0) + (s.awaiting_approval || 0) : id === "calendario" ? s.failed || 0 : id === "biblioteca" ? s.new || 0 : 0;
  };
  const showFlow = ["importar", "biblioteca", "editor", "ia", "calendario", "analytics"].includes(page);

  const sidebar = (
    <aside className="flex h-full w-[248px] flex-col border-r border-line bg-[#090c0b]">
      <div className="flex items-center gap-3 px-5 py-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-[9px] border border-neon/50 bg-neon/10">
          <svg viewBox="0 0 32 32" className="h-5 w-5"><path d="M7 6h11l7 10-7 10H7z" fill="none" stroke="#39FF14" strokeWidth="3" strokeLinejoin="round" /></svg>
        </div>
        <div className="leading-tight">
          <div className="font-hud text-[13px] font-bold tracking-[.22em] text-ink">DARK MEDIA</div>
          <div className="text-[10px] font-medium tracking-[.3em] text-neon/80">ENGINE {status?.version ? `v${status.version}` : ""}</div>
        </div>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.group}>
            <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-[.14em] text-muted">{g.group}</div>
            <div className="space-y-0.5">
              {g.items.map((it) => {
                const on = it.id === page; const b = badge(it.id);
                return (
                  <button key={it.id} onClick={() => go(it.id)} aria-current={on ? "page" : undefined}
                    className={`group relative flex w-full items-center gap-3 rounded-ctl px-2.5 py-2 text-left text-[13px] font-medium transition ${on ? "bg-neon/10 text-ink" : "text-ink2 hover:bg-panel2 hover:text-ink"}`}>
                    {on && <span className="absolute left-0 top-1.5 h-[calc(100%-12px)] w-[3px] rounded-full bg-neon" />}
                    <span className={on ? "text-neon" : "text-muted group-hover:text-ink2"}>{it.icon}</span>
                    <span className="flex-1 truncate">{it.label}</span>
                    {b > 0 && <span className={`rounded-full px-1.5 font-mono text-[10px] ${it.id === "calendario" ? "bg-danger/15 text-danger" : it.id === "ia" ? "bg-warn/15 text-warn" : "bg-white/5 text-ink2"}`}>{b}</span>}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>
      <div className="space-y-2 border-t border-line p-3">
        <div className="flex flex-wrap gap-1.5 px-1">
          <Chip ok={!!status?.ffmpeg} label="FFmpeg" />
          <Chip ok={!!status?.ai} label={status?.ai ? `IA ${status.ai_provider}` : "IA off"} />
          <Chip ok={!!status?.whisper} label="Whisper" />
        </div>
        <button className={`btn w-full ${status?.kill_switch ? "btn-primary" : "btn-danger"}`} onClick={kill} title="Interromper ou retomar todas as automações">
          <Power size={14} />{status?.kill_switch ? "Retomar automações" : "Parar tudo"}
        </button>
      </div>
    </aside>
  );

  return (
    <AppCtx.Provider value={{ profiles: list, current, setCurrent, reloadProfiles, go, page, overview, reloadOverview }}>
      <div className="hud-bg flex min-h-full">
        <div className="sticky top-0 hidden h-screen shrink-0 lg:block">{sidebar}</div>
        {drawer && (
          <div className="fixed inset-0 z-50 lg:hidden" onClick={() => setDrawer(false)}>
            <div className="absolute inset-0 bg-black/60" />
            <div className="relative h-full w-[248px]" onClick={(e) => e.stopPropagation()}>{sidebar}</div>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-40 border-b border-line bg-void/85 backdrop-blur">
            <div className="flex flex-wrap items-center gap-3 px-4 py-3 lg:px-6">
              <button className="btn btn-ghost !px-2 lg:hidden" onClick={() => setDrawer(true)} aria-label="Abrir menu"><Menu size={18} /></button>
              <div className="min-w-0 flex-1">
                <h1 className="flex items-center gap-2 text-[17px] font-semibold text-ink"><span className="text-neon">{item.icon}</span>{item.label}</h1>
                <p className="hidden truncate text-[12px] text-ink2 sm:block">{item.desc}</p>
              </div>
              <label className="order-last flex w-full items-center gap-2 sm:order-none sm:w-auto">
                <span className="hidden text-[12px] text-muted md:inline">Perfil</span>
                <select className="inp sm:!w-auto sm:min-w-[200px] sm:max-w-[260px]" value={current?.id ?? ""} onChange={(e) => setCurrent(Number(e.target.value))} aria-label="Perfil ativo">
                  {list.length === 0 && <option value="">Nenhum perfil</option>}
                  {list.map((p) => <option key={p.id} value={p.id}>{p.name}{p.username ? ` · @${p.username}` : ""}</option>)}
                </select>
              </label>
            </div>
            {showFlow && current && <FlowBar page={page} stages={overview?.stages} go={go} />}
          </header>
          {status?.kill_switch && (
            <div className="flex items-center justify-center gap-3 border-b border-danger/40 bg-danger/10 px-6 py-2 text-[13px] text-[#ffb3c0]">
              <Power size={14} /> Todas as automações estão interrompidas: nada será publicado nem processado automaticamente.
              <button className="btn !min-h-0 !py-1" onClick={kill}>Retomar</button>
            </div>
          )}
          <main className="mx-auto w-full max-w-[1680px] flex-1 px-4 py-5 lg:px-6"><Suspense fallback={<div className="flex items-center gap-2 py-16 text-ink2"><Spinner /> Carregando…</div>}>{view}</Suspense></main>
        </div>
      </div>
      {drawer && <button className="fixed right-3 top-3 z-[60] btn lg:hidden" onClick={() => setDrawer(false)} aria-label="Fechar menu"><X size={16} /></button>}
    </AppCtx.Provider>
  );
}

function Chip({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium ring-1 ring-inset ${ok ? "text-neon ring-neon/30" : "text-muted ring-line2"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-neon" : "bg-muted"}`} />{label}
    </span>
  );
}

export default function App() {
  return <ToastProvider><Shell /></ToastProvider>;
}
