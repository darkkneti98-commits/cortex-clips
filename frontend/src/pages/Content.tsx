import { useEffect, useState } from "react";
import { useApp } from "../App";
import { api, Clip, Content, PLATFORM_COLOR, PLATFORM_LABEL } from "../services/api";
import { Empty, Field, Panel, Seg, usePoll, useToast } from "../components/ui";

const PLATS = ["instagram", "facebook", "youtube", "tiktok", "pinterest", "threads", "x"];
const EMPTY: Omit<Content, "id" | "platform"> = { title: "", description: "", hashtags: [], keywords: [], cta: "", cover_text: "", pinned_comment: "", source: "manual", approved: false };

export default function ContentPage() {
  const { current, go } = useApp();
  const toast = useToast();
  const [clips, reload] = usePoll(() => current ? api.get<Clip[]>(`/api/clips?profile_id=${current.id}&status=rendered`) : Promise.resolve([]), 0, [current?.id]);
  const [limits] = usePoll(() => api.get<Record<string, { desc: number; tags: number; title: number }>>("/api/content/limits"), 0);
  const [cid, setCid] = useState<number | null>(null);
  const [plat, setPlat] = useState("instagram");
  const [form, setForm] = useState<typeof EMPTY>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"rapido" | "editar">("rapido");
  const list = clips || [];
  const clip = list.find((c) => c.id === cid) || list[0];
  const networks = current?.networks?.length ? current.networks.filter((n) => PLATS.includes(n)) : ["instagram", "tiktok", "youtube"];

  useEffect(() => {
    const c = clip?.contents?.find((x) => x.platform === plat);
    setForm(c ? { ...c } : EMPTY);
  }, [clip?.id, plat, clips]);

  if (!current) return <Empty title="Crie um perfil primeiro" />;
  if (!list.length) return <Empty title="Nenhum corte pronto">Renderize cortes no Editor para gerar títulos, descrições e hashtags.<div className="mt-3"><button className="btn" onClick={() => go("editor")}>Ir para o Editor</button></div></Empty>;

  const modeBar = (
    <div className="hud mb-4 flex gap-1 p-1">
      {([["rapido", "Aprovação rápida"], ["editar", "Editar textos"]] as const).map(([v, l]) => (
        <button key={v} onClick={() => setMode(v)} className={`flex-1 rounded-[7px] py-2 text-[13px] font-semibold ${mode === v ? "bg-neon/10 text-neon ring-1 ring-neon/40" : "text-muted"}`}>{l}</button>
      ))}
    </div>
  );
  if (mode === "rapido") return <>{modeBar}<QuickApprove clips={list} networks={networks} reload={reload}
    onEdit={(id) => { setCid(id); setMode("editar"); }} /></>;

  const gen = async (all: boolean) => {
    setBusy(true);
    try {
      const r = await api.post<{ generated: number }>("/api/content/generate", { clip_ids: all ? list.map((c) => c.id) : [clip!.id], platforms: networks, overwrite: !all });
      toast(`${r.generated} texto(s) gerado(s)`); reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const save = async (approved: boolean) => {
    try { await api.put(`/api/content/${clip!.id}/${plat}`, { ...form, approved }); toast(approved ? "Aprovado" : "Salvo"); reload(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const lim = limits?.[plat];
  const full = `${form.description}\n\n${form.hashtags.map((h) => "#" + h).join(" ")}`.trim();

  return (
    <>{modeBar}
    <div className="grid gap-5 xl:grid-cols-[300px_minmax(0,1fr)]">
      <Panel title={`Cortes prontos (${list.length})`} bodyClass="p-2" right={<button className="btn !px-2 !py-1" disabled={busy} onClick={() => gen(true)}>IA em todos</button>}>
        <div className="max-h-[75vh] space-y-1.5 overflow-y-auto">
          {list.map((c) => {
            const done = (c.contents || []).filter((x) => x.approved).length;
            return (
              <button key={c.id} onClick={() => setCid(c.id)} className={`flex w-full gap-2 rounded-ctl border p-1.5 text-left ${clip?.id === c.id ? "border-neon bg-neon/5" : "border-line hover:border-neon/40"}`}>
                {c.thumb && <img src={c.thumb} alt="" className="h-16 w-9 object-cover" />}
                <div className="min-w-0 text-[12px]">
                  <div className="text-neon-soft">#{c.id} · {c.duration.toFixed(0)}s</div>
                  <div className="line-clamp-2 text-muted">{c.headline || c.video_name}</div>
                  <div className="text-[10px] text-cyan-hud">{(c.contents || []).length} textos · {done} aprovados</div>
                </div>
              </button>
            );
          })}
        </div>
      </Panel>
      {clip && (
        <div className="grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
          <div className="space-y-3">
            <video key={clip.id} src={clip.output_url || ""} controls className="w-full rounded-ctl border border-line bg-black" />
            <button className="btn btn-primary w-full" disabled={busy} onClick={() => gen(false)}>{busy ? "Gerando…" : "Gerar textos com IA"}</button>
            <p className="text-[11px] text-muted">Sem IA configurada, o sistema usa regras simples (marcado como “regra”). Configure Gemini/OpenAI em Sistema.</p>
          </div>
          <Panel title="Texto por plataforma">
            <div className="mb-4 flex flex-wrap gap-1">
              {PLATS.map((p) => {
                const c = clip.contents?.find((x) => x.platform === p);
                return <button key={p} onClick={() => setPlat(p)} className="border px-2.5 py-1 text-[11px] uppercase tracking-wider"
                  style={{ color: plat === p ? PLATFORM_COLOR[p] : "#76857b", borderColor: plat === p ? PLATFORM_COLOR[p] : "#1d2622", background: plat === p ? PLATFORM_COLOR[p] + "18" : "" }}>
                  {PLATFORM_LABEL[p]} {c ? (c.approved ? "✔" : "•") : ""}</button>;
              })}
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              {lim?.title ? <Field label={`Título (${form.title.length}/${lim.title})`}><input className="inp" maxLength={lim.title} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field> : null}
              <Field label="Texto da capa"><input className="inp" maxLength={60} value={form.cover_text} onChange={(e) => setForm({ ...form, cover_text: e.target.value })} /></Field>
              <div className="md:col-span-2"><Field label={`Descrição / legenda (${full.length}/${lim?.desc ?? "—"})`}>
                <textarea className={`inp h-36 ${lim && full.length > lim.desc ? "!border-danger" : ""}`} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field></div>
              <Field label={`Hashtags (até ${lim?.tags ?? "?"}) — separe por espaço`}><input className="inp" value={form.hashtags.map((h) => "#" + h).join(" ")} onChange={(e) => setForm({ ...form, hashtags: e.target.value.split(/[\s,]+/).map((h) => h.replace(/^#/, "")).filter(Boolean) })} /></Field>
              <Field label="Chamada para ação"><input className="inp" value={form.cta} onChange={(e) => setForm({ ...form, cta: e.target.value })} /></Field>
              <Field label="Comentário para fixar"><input className="inp" value={form.pinned_comment} onChange={(e) => setForm({ ...form, pinned_comment: e.target.value })} /></Field>
              <Field label="Palavras-chave"><input className="inp" value={form.keywords.join(", ")} onChange={(e) => setForm({ ...form, keywords: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></Field>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-3">
              <span className="text-[11px] text-muted">Origem: <span className="text-neon-soft">{form.source}</span> {form.approved && "· aprovado ✔"}</span>
              <button className="btn ml-auto" onClick={() => navigator.clipboard.writeText(full).then(() => toast("Copiado"))}>⧉ Copiar</button>
              <button className="btn" onClick={() => save(false)}>Salvar</button>
              <button className="btn btn-primary" onClick={() => save(true)}>✔ Aprovar</button>
            </div>
          </Panel>
        </div>
      )}
    </div>
    </>
  );
}

const isApproved = (c: Clip, nets: string[]) => nets.every((n) => c.contents?.some((x) => x.platform === n && x.approved));

function QuickApprove({ clips, networks, reload, onEdit }: { clips: Clip[]; networks: string[]; reload: () => void; onEdit: (id: number) => void }) {
  const toast = useToast();
  const [filter, setFilter] = useState<"pend" | "ok" | "all">("pend");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [playing, setPlaying] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const pend = clips.filter((c) => !isApproved(c, networks));
  const ok = clips.filter((c) => isApproved(c, networks));
  const shown = filter === "pend" ? pend : filter === "ok" ? ok : clips;
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const approve = async (ids: number[], approved = true) => {
    if (!ids.length) return toast("Marque pelo menos um vídeo", "err");
    setBusy(true);
    try {
      await api.post("/api/content/approve-many", { clip_ids: ids, approved });
      toast(approved ? `${ids.length} vídeo(s) aprovado(s)` : `${ids.length} voltaram para pendentes`, approved ? "ok" : "info");
      setSel(new Set()); reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const ids = [...sel];

  return (
    <div className="space-y-4">
      <div className="hud sticky top-0 z-20 flex flex-wrap items-center gap-2 px-4 py-3">
        <Seg value={filter} onChange={(v) => { setFilter(v); setSel(new Set()); }} options={[
          { v: "pend", l: `⏳ Pendentes (${pend.length})` }, { v: "ok", l: `✔ Aprovados (${ok.length})` }, { v: "all", l: `Todos (${clips.length})` }]} />
        <button className="btn" onClick={() => setSel(sel.size === shown.length && shown.length ? new Set() : new Set(shown.map((c) => c.id)))}>
          {sel.size === shown.length && shown.length ? "☐ Desmarcar todos" : "☑ Marcar todos"}</button>
        <span className="text-[12px] text-muted">{ids.length} marcado(s)</span>
        <div className="ml-auto flex flex-wrap gap-2">
          {filter !== "pend" && <button className="btn" disabled={busy || !ids.length} onClick={() => approve(ids, false)}>↺ Voltar p/ pendente ({ids.length})</button>}
          {filter !== "ok" && <button className="btn btn-primary !px-5" disabled={busy || !ids.length} onClick={() => approve(ids)}>✓ Aprovar marcados ({ids.length})</button>}
          {filter === "pend" && pend.length > 0 && <button className="btn" disabled={busy} onClick={() => confirm(`Aprovar os ${pend.length} vídeos pendentes?`) && approve(pend.map((c) => c.id))}>✔✔ Aprovar todos os pendentes</button>}
        </div>
      </div>
      <p className="text-[12px] text-muted">Clique no vídeo para assistir. Marque os que estão bons e clique em <span className="text-neon">Aprovar marcados</span>: os textos de {networks.map((n) => PLATFORM_LABEL[n]).join(" e ")} são aprovados juntos e as postagens que aguardavam aprovação são liberadas.</p>
      {shown.length === 0 ? <Empty title={filter === "pend" ? "Nada pendente 🎉" : "Nenhum vídeo aqui"}>{filter === "pend" ? "Todos os vídeos prontos já foram aprovados." : ""}</Empty> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-7">
          {shown.map((c) => {
            const okc = isApproved(c, networks);
            const ig = c.contents?.find((x) => x.platform === networks[0]) || c.contents?.[0];
            return (
              <div key={c.id} className={`flex flex-col overflow-hidden rounded-card border bg-panel2 transition ${sel.has(c.id) ? "border-neon shadow-neon" : okc ? "border-neon/30" : "border-line hover:border-neon/50"}`}>
                <div className="relative aspect-[9/16] w-full overflow-hidden bg-black">
                  {playing === c.id && c.output_url ? <video src={c.output_url} autoPlay controls className="h-full w-full object-contain" /> : (
                    <button className="block h-full w-full" onClick={() => setPlaying(c.id)} title="Assistir">
                      {c.thumb && <img src={c.thumb} alt="" loading="lazy" className="h-full w-full object-cover" />}
                      <span className="absolute inset-0 flex items-center justify-center text-4xl text-white/80 drop-shadow">▶</span>
                    </button>
                  )}
                  <label className="absolute left-1 top-1 flex cursor-pointer items-center gap-1 bg-black/80 px-1.5 py-1 text-[11px] text-neon">
                    <input type="checkbox" checked={sel.has(c.id)} onChange={() => toggle(c.id)} /> marcar
                  </label>
                  <span className={`absolute right-1 top-1 px-1.5 py-[1px] text-[10px] font-bold tracking-wider ${okc ? "bg-neon text-black" : "bg-warn text-black"}`}>{okc ? "APROVADO" : "PENDENTE"}</span>
                  <span className="absolute bottom-1 right-1 bg-black/80 px-1 text-[11px] text-neon">{c.duration.toFixed(0)}s</span>
                </div>
                <div className="flex flex-1 flex-col gap-1.5 p-2">
                  <div className="line-clamp-2 text-[12px] text-neon-soft" title={c.headline}>{c.headline || c.video_name}</div>
                  <div className="line-clamp-3 text-[11px] text-muted" title={ig?.description}>{ig?.description || "sem legenda ainda (será criada ao aprovar)"}</div>
                  <div className="flex flex-wrap gap-1">
                    {networks.map((n) => { const x = c.contents?.find((y) => y.platform === n); return (
                      <span key={n} className="border px-1 text-[10px]" style={{ color: PLATFORM_COLOR[n], borderColor: PLATFORM_COLOR[n] + "66" }}>{PLATFORM_LABEL[n]} {x?.approved ? "✔" : "•"}</span>); })}
                  </div>
                  <div className="mt-auto flex gap-1 pt-1">
                    {okc ? <button className="btn flex-1 !px-1 !py-1.5 !text-[11px]" disabled={busy} onClick={() => approve([c.id], false)}>↺ Desfazer</button>
                      : <button className="btn btn-primary flex-1 !px-1 !py-1.5 !text-[11px]" disabled={busy} onClick={() => approve([c.id])}>✔ Aprovar</button>}
                    <button className="btn !px-2 !py-1.5 !text-[11px]" title="Editar textos" onClick={() => onEdit(c.id)}>✎</button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
