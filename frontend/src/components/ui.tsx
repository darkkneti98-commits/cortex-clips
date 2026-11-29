import { ReactNode, useEffect, useRef, useState, createContext, useContext, useCallback } from "react";
import { api, ConsoleMsg } from "../services/api";

export function Panel({ title, icon, right, children, className = "", bodyClass = "p-4" }: {
  title?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <section className={`hud ${className}`}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h3 className="flex min-w-0 items-center gap-2 text-[13px] font-semibold text-ink">
            {icon && <span className="flex shrink-0 text-neon/90">{icon}</span>}<span className="truncate">{title}</span>
          </h3>
          {right}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="lbl">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] leading-snug text-muted">{hint}</span>}
    </label>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className="flex w-full items-center gap-3 rounded-ctl py-1.5 text-left text-[13px]">
      <span className={`relative h-5 w-9 shrink-0 rounded-full border transition ${checked ? "border-neon bg-neon/25" : "border-line2 bg-[#0a0d0c]"}`}>
        <span className={`absolute top-[2px] h-3.5 w-3.5 rounded-full transition-all ${checked ? "left-[17px] bg-neon" : "left-[2px] bg-muted"}`} />
      </span>
      <span className={checked ? "text-ink" : "text-ink2"}>{label}</span>
    </button>
  );
}

export function Seg<T extends string>({ value, options, onChange }: { value: T; options: { v: T; l: ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex flex-wrap gap-0.5 rounded-ctl border border-line2 bg-[#090c0b] p-0.5">
      {options.map((o) => (
        <button key={o.v} type="button" onClick={() => onChange(o.v)}
          className={`flex-1 whitespace-nowrap rounded-[5px] px-2.5 py-1 text-[12px] font-medium transition ${value === o.v ? "bg-neon/15 text-neon ring-1 ring-neon/40" : "text-ink2 hover:bg-panel2 hover:text-ink"}`}>
          {o.l}
        </button>
      ))}
    </div>
  );
}

const STATUS: Record<string, [string, string]> = {
  imported: ["Importado", "text-cyan-hud bg-cyan-hud/10 ring-cyan-hud/30"], queued: ["Na fila", "text-warn bg-warn/10 ring-warn/30"],
  analyzing: ["Analisando", "text-warn bg-warn/10 ring-warn/30"], analyzed: ["Analisado", "text-neon bg-neon/10 ring-neon/30"],
  suggested: ["Sugerido", "text-cyan-hud bg-cyan-hud/10 ring-cyan-hud/30"], approved: ["Aprovado", "text-neon-soft bg-neon/10 ring-neon/25"],
  rendering: ["Renderizando", "text-warn bg-warn/10 ring-warn/30"], rendered: ["Pronto", "text-neon bg-neon/10 ring-neon/35"],
  error: ["Erro", "text-danger bg-danger/10 ring-danger/35"], scheduled: ["Agendado", "text-cyan-hud bg-cyan-hud/10 ring-cyan-hud/30"],
  awaiting_approval: ["Aguarda aprovação", "text-warn bg-warn/10 ring-warn/30"], publishing: ["Publicando", "text-warn bg-warn/10 ring-warn/30"],
  processing: ["Processando", "text-warn bg-warn/10 ring-warn/30"], published: ["Publicado", "text-neon bg-neon/10 ring-neon/35"],
  failed: ["Falhou", "text-danger bg-danger/10 ring-danger/35"], assisted: ["Exportado", "text-[#c9a7ff] bg-[#c9a7ff]/10 ring-[#c9a7ff]/30"],
  cancelled: ["Cancelado", "text-muted bg-white/5 ring-line2"], duplicate: ["Repetido", "text-warn bg-warn/10 ring-warn/30"],
  connected: ["Conectado", "text-neon bg-neon/10 ring-neon/35"], disconnected: ["Desconectado", "text-muted bg-white/5 ring-line2"],
  choose: ["Escolher conta", "text-warn bg-warn/10 ring-warn/30"], running: ["Executando", "text-warn bg-warn/10 ring-warn/30"],
  done: ["Concluído", "text-neon bg-neon/10 ring-neon/30"], assisted_acc: ["Assistido", "text-[#c9a7ff] bg-[#c9a7ff]/10 ring-[#c9a7ff]/30"],
};
export function Status({ s }: { s: string }) {
  const [l, c] = STATUS[s] || [s, "text-muted bg-white/5 ring-line2"];
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2 py-[1px] text-[11px] font-medium ring-1 ring-inset ${c}`}>{l}</span>;
}

export function Progress({ value, className = "" }: { value: number; className?: string }) {
  return (
    <div className={`relative h-1.5 overflow-hidden rounded-full bg-[#16201b] ${className}`}>
      <div className="h-full rounded-full bg-neon transition-all" style={{ width: `${Math.round(value * 100)}%` }} />
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/70 p-3 backdrop-blur-sm sm:p-6" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" className={`hud rise my-6 w-full shadow-2xl ${wide ? "max-w-5xl" : "max-w-xl"}`} onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h3 className="text-[15px] font-semibold text-ink">{title}</h3>
          <button className="btn btn-ghost !min-h-0 px-2 py-1" onClick={onClose} aria-label="Fechar">✕</button>
        </header>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-card border border-dashed border-line2 px-6 py-12 text-center">
      <div className="text-[14px] font-semibold text-ink">{title}</div>
      {children && <div className="max-w-md text-[13px] text-ink2">{children}</div>}
    </div>
  );
}

export function Kpi({ label, value, sub, accent = "text-ink", icon, onClick }: { label: string; value: ReactNode; sub?: ReactNode; accent?: string; icon?: ReactNode; onClick?: () => void }) {
  const C = onClick ? "button" : "div";
  return (
    <C onClick={onClick} className={`hud flex w-full flex-col justify-start px-4 py-3.5 text-left ${onClick ? "transition hover:border-line2 hover:bg-panel2" : ""}`}>
      <div className="flex items-center justify-between gap-2 text-[12px] font-medium text-ink2">{label}{icon && <span className="text-muted">{icon}</span>}</div>
      <div className={`mt-1 font-mono text-[26px] font-semibold leading-tight tabular ${accent}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-muted">{sub}</div>}
    </C>
  );
}

export function Spinner({ className = "" }: { className?: string }) {
  return <span className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-neon/25 border-t-neon ${className}`} aria-label="Carregando" />;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

/** Cabeçalho de seção dentro de uma página (título + ações). */
export function Toolbar({ children, right }: { children?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="min-w-0 flex-1 text-[13px] text-ink2">{children}</div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export const chartTheme = {
  grid: "#1d2622", axis: { fill: "#76857b", fontSize: 11 },
  tooltip: { contentStyle: { background: "#0c100e", border: "1px solid #2a362f", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#a9b6ae" }, itemStyle: { color: "#e6ede8" } },
};

// ---------------- toasts ----------------
type Toast = { id: number; msg: string; kind: "ok" | "err" | "info" };
const ToastCtx = createContext<(msg: string, kind?: Toast["kind"]) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((msg: string, kind: Toast["kind"] = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, msg, kind }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "err" ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[70] flex w-[360px] max-w-[92vw] flex-col gap-2">
        {items.map((t) => (
          <div key={t.id} role="status" className={`hud rise px-4 py-3 text-[13px] shadow-xl ${t.kind === "err" ? "!border-danger/50 text-[#ffc2cc]" : t.kind === "info" ? "text-cyan-hud" : "text-ink"}`}>
            <span className={`mr-2 font-bold ${t.kind === "err" ? "text-danger" : t.kind === "info" ? "text-cyan-hud" : "text-neon"}`}>{t.kind === "err" ? "✕" : t.kind === "info" ? "i" : "✓"}</span>{t.msg}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

// ---------------- polling ----------------
export function usePoll<T>(fn: () => Promise<T>, ms: number, deps: unknown[] = []): [T | undefined, () => void, boolean] {
  const [data, setData] = useState<T>();
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const load = useCallback(() => {
    fnRef.current().then(setData).catch(() => {}).finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    setLoading(true);
    load();
    if (!ms) return;
    const t = setInterval(() => document.visibilityState === "visible" && load(), ms);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return [data, load, loading];
}

// ---------------- console J.A.R.V.I.S. ----------------
export function JarvisConsole({ height = "h-48" }: { height?: string }) {
  const [msgs, setMsgs] = useState<ConsoleMsg[]>([]);
  const last = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const m = await api.get<ConsoleMsg[]>(`/api/system/console?after=${last.current}`);
        if (alive && m.length) {
          last.current = m[m.length - 1].id;
          setMsgs((x) => [...x, ...m].slice(-200));
        }
      } catch { /* */ }
    };
    tick();
    const t = setInterval(tick, 2000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }); }, [msgs]);
  return (
    <Panel title="Atividade do sistema" icon="▣" bodyClass="p-0">
      <div ref={box} className={`${height} overflow-y-auto rounded-b-card bg-[#080b0a] px-3 py-2 font-mono text-[12px] leading-relaxed`}>
        {msgs.length === 0 && <div className="text-muted">Aguardando eventos…</div>}
        {msgs.map((m) => (
          <div key={m.id} className={m.level === "error" ? "text-danger" : m.level === "warn" ? "text-warn" : "text-ink2"}>
            <span className="text-muted">{new Date(m.ts * 1000).toLocaleTimeString("pt-BR")}</span>{" "}
            <span className={m.source.startsWith("J.A.R") ? "text-cyan-hud" : "text-neon/80"}>{m.source}</span> · {m.msg}
          </div>
        ))}
              </div>
    </Panel>
  );
}

export function useDebounced<T>(value: T, ms = 400): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}
