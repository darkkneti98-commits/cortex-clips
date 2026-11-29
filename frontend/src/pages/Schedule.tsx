import { useMemo, useState } from "react";
import { useApp } from "../App";
import { Account, api, Clip, fmtDate, PLATFORM_COLOR, PLATFORM_LABEL, Post } from "../services/api";
import { Empty, Field, Modal, Panel, Seg, Status, Toggle, usePoll, useToast } from "../components/ui";
import TikTokReview from "../components/TikTokReview";

const WD = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

export default function Schedule() {
  const { current } = useApp();
  const toast = useToast();
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [posts, reload] = usePoll(() => current ? api.get<Post[]>(`/api/posts?profile_id=${current.id}`) : Promise.resolve([]), 8000, [current?.id]);
  const [accounts] = usePoll(() => current ? api.get<Account[]>(`/api/integrations/accounts?profile_id=${current.id}`) : Promise.resolve([]), 0, [current?.id]);
  const [day, setDay] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [detail, setDetail] = useState<Post | null>(null);
  const list = posts || [];
  const byDay = useMemo(() => {
    const m: Record<string, Post[]> = {};
    list.forEach((p) => { const d = new Date(p.scheduled_at); const k = `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; (m[k] ||= []).push(p); });
    Object.values(m).forEach((a) => a.sort((x, y) => x.scheduled_at.localeCompare(y.scheduled_at)));
    return m;
  }, [list]);
  if (!current) return <Empty title="Crie um perfil primeiro" />;

  const awaiting = list.filter((p) => p.status === "awaiting_approval");
  const queue = list.filter((p) => ["scheduled", "awaiting_approval", "publishing", "processing"].includes(p.status)).sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));
  const first = new Date(month); const startPad = first.getDay();
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((startPad + days) / 7) * 7 }, (_, i) => i - startPad + 1);
  const todayKey = (() => { const d = new Date(); return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; })();
  const approveAll = async () => { const r = await api.post<{ approved: number }>("/api/posts/approve-many", { ids: awaiting.map((p) => p.id) }); toast(`${r.approved} aprovadas`); reload(); };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[13px] text-ink2">{queue.length} na fila · {list.filter((p) => p.status === "failed").length} com falha</span>
        <div className="ml-auto flex flex-wrap gap-2">
          {awaiting.length > 0 && <button className="btn" onClick={approveAll}>✔ Aprovar todas ({awaiting.length})</button>}
          <button className="btn btn-primary" onClick={() => setNewOpen(true)}>＋ Agendar cortes</button>
        </div>
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Panel title={month.toLocaleDateString("pt-BR", { month: "long", year: "numeric" })} right={
          <div className="flex gap-1">
            <button className="btn !px-2 !py-1" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>◀</button>
            <button className="btn !px-2 !py-1" onClick={() => { const d = new Date(); setMonth(new Date(d.getFullYear(), d.getMonth(), 1)); }}>Hoje</button>
            <button className="btn !px-2 !py-1" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>▶</button>
          </div>}>
          <div className="grid grid-cols-7 gap-px overflow-hidden rounded-ctl bg-line">
            {WD.map((w) => <div key={w} className="bg-panel py-1.5 text-center text-[11px] tracking-widest text-muted">{w}</div>)}
            {cells.map((d, i) => {
              const k = `${month.getFullYear()}-${month.getMonth()}-${d}`;
              const ps = d > 0 && d <= days ? byDay[k] || [] : [];
              return (
                <button key={i} disabled={d < 1 || d > days} onClick={() => setDay(k)}
                  className={`flex min-h-[92px] flex-col justify-start bg-panel p-1.5 text-left transition hover:bg-panel2 ${d < 1 || d > days ? "opacity-20" : ""} ${k === todayKey ? "outline outline-1 outline-neon" : ""}`}>
                  {d > 0 && d <= days && <div className={`text-[11px] ${k === todayKey ? "text-neon" : "text-muted"}`}>{d}</div>}
                  <div className="mt-1 space-y-0.5">
                    {ps.slice(0, 4).map((p) => (
                      <div key={p.id} className="flex items-center gap-1 truncate text-[10px]" style={{ color: PLATFORM_COLOR[p.platform] }}>
                        <span className={`h-1.5 w-1.5 shrink-0 ${p.status === "published" ? "bg-neon" : p.status === "failed" ? "bg-danger" : p.status === "awaiting_approval" ? "bg-warn" : p.status === "assisted" ? "bg-[#c9a7ff]" : p.status === "cancelled" ? "bg-muted" : "bg-cyan-hud"}`} />
                        {new Date(p.scheduled_at).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })} {PLATFORM_LABEL[p.platform]}
                      </div>
                    ))}
                    {ps.length > 4 && <div className="text-[10px] text-muted">+{ps.length - 4}</div>}
                  </div>
                </button>
              );
            })}
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-[11px] text-muted">
            <span><span className="mr-1 inline-block h-2 w-2 bg-cyan-hud" />agendado</span><span><span className="mr-1 inline-block h-2 w-2 bg-warn" />aguarda aprovação</span>
            <span><span className="mr-1 inline-block h-2 w-2 bg-neon" />publicado</span><span><span className="mr-1 inline-block h-2 w-2 bg-[#c9a7ff]" />exportado (assistido)</span><span><span className="mr-1 inline-block h-2 w-2 bg-danger" />falhou</span>
          </div>
        </Panel>
        <Panel title={`Fila (${queue.length})`} bodyClass="p-2">
          <div className="max-h-[70vh] space-y-1.5 overflow-y-auto">
            {queue.length === 0 && <div className="p-4 text-center text-[12px] text-muted">Fila vazia.</div>}
            {queue.map((p) => <PostRow key={p.id} p={p} onClick={() => setDetail(p)} />)}
          </div>
        </Panel>
      </div>
      <Panel title="Histórico" bodyClass="p-2">
        <div className="max-h-[50vh] space-y-1.5 overflow-y-auto">
          {list.filter((p) => !queue.includes(p)).slice(0, 200).map((p) => <PostRow key={p.id} p={p} onClick={() => setDetail(p)} />)}
          {list.length === queue.length && <div className="p-4 text-center text-[12px] text-muted">Sem histórico ainda.</div>}
        </div>
      </Panel>
      <Modal open={!!day} onClose={() => setDay(null)} title="Publicações do dia">
        <div className="space-y-1.5">{(day && byDay[day] || []).map((p) => <PostRow key={p.id} p={p} onClick={() => { setDay(null); setDetail(p); }} />)}
          {day && !byDay[day] && <div className="text-muted">Nada neste dia.</div>}</div>
      </Modal>
      {newOpen && <NewSchedule accounts={accounts || []} onClose={() => { setNewOpen(false); reload(); }} />}
      {detail && <PostDetail post={detail} onClose={() => { setDetail(null); reload(); }} />}
    </div>
  );
}

function PostRow({ p, onClick }: { p: Post; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex w-full items-center gap-2 rounded-ctl border border-line p-1.5 text-left hover:border-neon/50">
      {p.clip_thumb ? <img src={p.clip_thumb} alt="" className="h-12 w-7 object-cover" /> : <div className="h-12 w-7 bg-black" />}
      <div className="min-w-0 flex-1 text-[12px]">
        <div className="flex items-center gap-2"><span style={{ color: PLATFORM_COLOR[p.platform] }}>{PLATFORM_LABEL[p.platform]}</span><span className="text-muted">{fmtDate(p.scheduled_at)}</span>
          {p.slot_basis && <span className="text-[10px] text-muted">({p.slot_basis})</span>}</div>
        <div className="truncate text-muted">#{p.clip_id} {p.clip_headline}</div>
        {p.error && <div className="truncate text-[10px] text-danger">{p.error}</div>}
      </div>
      <Status s={p.status} />
    </button>
  );
}

function NewSchedule({ accounts, onClose }: { accounts: Account[]; onClose: () => void }) {
  const { current } = useApp();
  const toast = useToast();
  const [clips] = usePoll(() => api.get<Clip[]>(`/api/clips?profile_id=${current!.id}&status=rendered`), 0);
  const [posts] = usePoll(() => api.get<Post[]>(`/api/posts?profile_id=${current!.id}`), 0);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [targets, setTargets] = useState<Set<string>>(new Set([...accounts.filter((a) => a.status === "connected").map((a) => `a${a.id}`),
    ...accounts.filter((a) => a.platform === "facebook" && a.publish_mode === "api" && a.status === "connected" && a.extra.stories).map((a) => `s${a.id}`)]));
  const [mode, setMode] = useState<"auto" | "at" | "now">("auto");
  const [at, setAt] = useState(() => { const d = new Date(Date.now() + 3600e3); d.setMinutes(0, 0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); });
  const [interval, setInterval_] = useState(120);
  const [approval, setApproval] = useState(current!.mode === "semi");
  const posted = new Set((posts || []).filter((p) => p.status !== "cancelled").map((p) => p.clip_id));
  const assistedPlats = (current!.networks || []).filter((n) => !accounts.some((a) => a.platform === n));
  const submit = async () => {
    const t = [...targets].map((k) => k.startsWith("s") ? { platform: "facebook_story", account_id: Number(k.slice(1)) }
      : k.startsWith("a") ? { platform: accounts.find((a) => a.id === Number(k.slice(1)))!.platform, account_id: Number(k.slice(1)) } : { platform: k.slice(1), account_id: null });
    try {
      const r = await api.post<{ created: number[]; skipped: any[] }>("/api/schedule", { clip_ids: [...sel], targets: t, mode, at: mode === "at" ? at : null, interval_min: interval, require_approval: approval });
      toast(`${r.created.length} publicação(ões) criadas${r.skipped.length ? ` · ${r.skipped.length} ignoradas (duplicidade)` : ""}`);
      onClose();
    } catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <Modal open onClose={onClose} title="Agendar publicações" wide>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div>
          <div className="mb-2 flex items-center justify-between"><span className="lbl">Cortes prontos</span>
            <button className="btn !py-1" onClick={() => setSel(new Set((clips || []).filter((c) => !posted.has(c.id)).map((c) => c.id)))}>Selecionar não publicados</button></div>
          <div className="grid max-h-[55vh] grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-5">
            {(clips || []).map((c) => (
              <button key={c.id} onClick={() => setSel((s) => { const n = new Set(s); n.has(c.id) ? n.delete(c.id) : n.add(c.id); return n; })}
                className={`relative border ${sel.has(c.id) ? "border-neon shadow-neon" : "border-line"}`}>
                {c.thumb && <img src={c.thumb} alt="" className="aspect-[9/16] w-full object-cover" />}
                <span className="absolute left-1 top-1"><input type="checkbox" readOnly checked={sel.has(c.id)} /></span>
                {posted.has(c.id) && <span className="absolute bottom-1 left-1 bg-black/80 px-1 text-[9px] text-warn">já agendado</span>}
              </button>
            ))}
          </div>
          {(clips || []).length === 0 && <Empty title="Nenhum corte renderizado" />}
        </div>
        <div className="space-y-3">
          <span className="lbl">Destinos</span>
          <div className="space-y-1">
            {accounts.map((a) => <Toggle key={a.id} checked={targets.has(`a${a.id}`)} onChange={(v) => setTargets((s) => { const n = new Set(s); v ? n.add(`a${a.id}`) : n.delete(`a${a.id}`); return n; })}
              label={<span><span style={{ color: PLATFORM_COLOR[a.platform] }}>{PLATFORM_LABEL[a.platform]}</span> · {a.display_name} <span className="text-[10px]">({a.publish_mode === "api" ? (a.status === "connected" ? "API" : a.status) : "assistido"})</span></span>} />)}
            {accounts.filter((a) => a.platform === "facebook" && a.publish_mode === "api").map((a) => <Toggle key={`s${a.id}`} checked={targets.has(`s${a.id}`)} onChange={(v) => setTargets((s) => { const n = new Set(s); v ? n.add(`s${a.id}`) : n.delete(`s${a.id}`); return n; })}
              label={<span><span style={{ color: PLATFORM_COLOR.facebook_story }}>Facebook Stories</span> · {a.display_name} <span className="text-[10px]">(até 60 s)</span></span>} />)}
            {assistedPlats.map((n) => <Toggle key={n} checked={targets.has(`p${n}`)} onChange={(v) => setTargets((s) => { const x = new Set(s); v ? x.add(`p${n}`) : x.delete(`p${n}`); return x; })}
              label={<span><span style={{ color: PLATFORM_COLOR[n] }}>{PLATFORM_LABEL[n]}</span> <span className="text-[10px]">(sem conta — exportação assistida)</span></span>} />)}
          </div>
          <Field label="Quando"><Seg value={mode} onChange={setMode} options={[{ v: "auto", l: "Melhores horários" }, { v: "at", l: "Data/hora" }, { v: "now", l: "Agora" }]} /></Field>
          {mode === "auto" && <p className="text-[11px] text-muted">Usa os horários com melhor desempenho real; sem dados suficientes, usa seus horários preferidos como hipótese e reserva ~30% para testar novas faixas.</p>}
          {mode === "at" && <>
            <Field label="Primeira publicação"><input type="datetime-local" className="inp" value={at} onChange={(e) => setAt(e.target.value)} /></Field>
            <Field label="Intervalo entre cortes (min)"><input type="number" min={0} className="inp" value={interval} onChange={(e) => setInterval_(Number(e.target.value))} /></Field>
          </>}
          <Toggle checked={approval} onChange={setApproval} label="Exigir minha aprovação antes de publicar (vídeos já aprovados na tela de IA passam direto)" />
          <button className="btn btn-primary w-full" disabled={!sel.size || !targets.size} onClick={submit}>Agendar {sel.size} corte(s) × {targets.size} destino(s)</button>
          <p className="text-[11px] text-muted">Proteção anti-duplicidade: o mesmo vídeo nunca é agendado duas vezes na mesma conta.</p>
        </div>
      </div>
    </Modal>
  );
}

function PostDetail({ post, onClose }: { post: Post; onClose: () => void }) {
  const toast = useToast();
  const [at, setAt] = useState(() => { const d = new Date(post.scheduled_at); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); });
  const [url, setUrl] = useState(post.url || "");
  const [m, setM] = useState({ views: 0, reach: 0, likes: 0, comments: 0, shares: 0, saves: 0, followers_gained: 0 });
  const act = async (action: string, extra: any = {}) => {
    try { await api.post(`/api/posts/${post.id}`, { action, ...extra }); toast("Feito"); onClose(); } catch (e: any) { toast(e.message, "err"); }
  };
  const saveMetrics = async () => { await api.post(`/api/posts/${post.id}/metrics`, m); toast("Métricas registradas"); onClose(); };
  const [ttOpen, setTtOpen] = useState(false);
  const ttReview = post.platform === "tiktok" && !!(post.needs_tiktok_review || post.tiktok) && ["awaiting_approval", "scheduled", "failed"].includes(post.status);
  if (ttOpen) return <TikTokReview postId={post.id} onClose={() => setTtOpen(false)} onDone={onClose} />;
  return (
    <Modal open onClose={onClose} title={`Publicação #${post.id} — ${PLATFORM_LABEL[post.platform]}`}>
      <div className="space-y-3 text-[13px]">
        <div className="flex items-center gap-3"><Status s={post.status} /><span className="text-muted">{fmtDate(post.scheduled_at)}</span>{post.attempts > 0 && <span className="text-warn">{post.attempts} tentativa(s)</span>}</div>
        {post.url && <a href={post.url} target="_blank" rel="noreferrer" className="block truncate text-cyan-hud underline">{post.url}</a>}
        {post.error && <div className="border border-danger/40 bg-danger/10 p-2 text-[12px] text-[#ffb3c0]">{post.error}</div>}
        {post.export_path && <div className="rounded-ctl border border-line p-2 text-[12px]">Pasta pronta para postar manualmente:<br /><code className="break-all text-neon-soft">{post.export_path}</code><div className="mt-1 text-muted">Contém video.mp4, legenda.txt e capa.jpg. Depois de postar, cole o link abaixo e marque como publicado.</div></div>}
        <div className="flex flex-wrap gap-2">
          {ttReview && <button className="btn btn-primary" onClick={() => setTtOpen(true)}>{post.tiktok ? "Revisar opções do TikTok" : "Revisar e publicar no TikTok"}</button>}
          {post.status === "awaiting_approval" && !post.needs_tiktok_review && <button className="btn btn-primary" onClick={() => act("approve")}>✔ Aprovar</button>}
          {["scheduled", "awaiting_approval"].includes(post.status) && !post.needs_tiktok_review && <button className="btn" onClick={() => act("now")}>⚡ Publicar agora</button>}
          {["failed", "cancelled"].includes(post.status) && <button className="btn" onClick={() => act("retry")}>↻ Tentar de novo</button>}
          {!["published", "cancelled"].includes(post.status) && <button className="btn btn-danger" onClick={() => act("cancel")}>Cancelar</button>}
        </div>
        {["scheduled", "awaiting_approval", "failed"].includes(post.status) && (
          <div className="flex items-end gap-2"><Field label="Reagendar para"><input type="datetime-local" className="inp" value={at} onChange={(e) => setAt(e.target.value)} /></Field><button className="btn" onClick={() => act("reschedule", { at })}>OK</button></div>
        )}
        {["assisted", "failed", "scheduled"].includes(post.status) && (
          <div className="flex items-end gap-2"><Field label="Link do post publicado manualmente"><input className="inp" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" /></Field><button className="btn" onClick={() => act("mark_published", { url })}>Marcar publicado</button></div>
        )}
        {["published", "assisted"].includes(post.status) && (
          <div className="rounded-ctl border border-line p-3">
            <span className="lbl">Registrar métricas reais (vistas no app da rede)</span>
            <div className="grid grid-cols-4 gap-2">
              {(Object.keys(m) as (keyof typeof m)[]).map((k) => <Field key={k} label={{ views: "Views", reach: "Alcance", likes: "Curtidas", comments: "Coment.", shares: "Compart.", saves: "Salvos", followers_gained: "Seguid." }[k]}>
                <input type="number" min={0} className="inp !px-1.5" value={m[k]} onChange={(e) => setM({ ...m, [k]: Number(e.target.value) })} /></Field>)}
            </div>
            <button className="btn mt-2 w-full" onClick={saveMetrics}>Salvar métricas</button>
          </div>
        )}
      </div>
    </Modal>
  );
}
