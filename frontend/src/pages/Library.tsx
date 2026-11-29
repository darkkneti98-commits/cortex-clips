import { useRef, useState } from "react";
import { Film } from "lucide-react";
import { useApp } from "../App";
import { api, fmtDur, Video, Clip } from "../services/api";
import { Empty, Field, Modal, Panel, Progress, Seg, Status, Toggle, usePoll, useToast } from "../components/ui";
import { BarChart, Bar, ResponsiveContainer, XAxis, YAxis, Tooltip, ReferenceLine } from "recharts";

export default function Library() {
  const { current, go } = useApp();
  const toast = useToast();
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [detail, setDetail] = useState<Video | null>(null);
  const [view, setView] = useState<"new" | "used" | "all">("new");
  const [videos, reload] = usePoll(() => current ? api.get<Video[]>(`/api/videos?profile_id=${current.id}`) : Promise.resolve([]), 3000, [current?.id]);

  if (!current) return <Empty title="Crie um perfil primeiro">Os vídeos são organizados por perfil.</Empty>;

  const ids = [...sel];
  const analyze = async () => { await api.post("/api/videos/analyze", { ids }); toast(`${ids.length} vídeo(s) na fila de análise`, "info"); setSel(new Set()); reload(); };
  const whole = async () => { await api.post("/api/videos/use-whole", { ids, render: true }); toast(`${ids.length} vídeo(s) enviados para o editor`, "info"); setSel(new Set()); go("editor"); };
  const del = async (v: Video) => { if (confirm(`Excluir ${v.filename}?`)) { await api.del(`/api/videos/${v.id}`); reload(); } };
  const all = videos || [];
  const list = all.filter((v) => view === "all" || (view === "new" ? !v.used : v.used));
  const groups: [string, Video[]][] = [];
  for (const v of list) {
    const b = v.batch || "Importações antigas";
    const g = groups.find((x) => x[0] === b);
    g ? g[1].push(v) : groups.push([b, [v]]);
  }
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] text-ink2">Selecione vídeos e escolha: <b className="text-ink">Analisar com IA</b> (a IA encontra os melhores trechos) ou <b className="text-ink">Usar inteiros</b> (cada vídeo vira um Reel).</span>
        <button className="btn ml-auto" onClick={() => go("importar")}>＋ Importar vídeos</button>
      </div>
      <Panel title={`${current.name} · ${list.length} vídeo(s)`} icon={<Film size={15} />}
        right={<div className="flex flex-wrap gap-2">
          <Seg value={view} onChange={(v: "new" | "used" | "all") => { setView(v); setSel(new Set()); }} options={[
            { v: "new", l: `Novos (${all.filter((v) => !v.used).length})` }, { v: "used", l: `Já editados (${all.filter((v) => v.used).length})` }, { v: "all", l: "Todos" }]} />
          <button className="btn" onClick={() => setSel(sel.size === list.length ? new Set() : new Set(list.map((v) => v.id)))}>{sel.size === list.length && list.length ? "Desmarcar" : "Marcar todos"}</button>
          <button className="btn" title="Procura vídeos com o mesmo conteúdo de Reels já feitos" onClick={async () => {
            const r = await api.post<any[]>("/api/videos/check-repeats", { profile_id: current.id });
            toast(r.length ? `${r.length} vídeo(s) repetidos separados` : "Nenhum vídeo repetido encontrado", r.length ? "info" : "ok"); reload();
          }}>Verificar repetidos</button>
          <button className="btn" disabled={!ids.length} onClick={whole} title="Cada vídeo vira um corte inteiro, renderizado com o template padrão">Usar inteiros ({ids.length})</button>
          <button className="btn btn-primary" disabled={!ids.length} onClick={analyze}>Analisar e cortar ({ids.length})</button>
        </div>}>
        {list.length === 0 ? <Empty title={view === "new" ? "Nenhum vídeo novo" : "Biblioteca vazia"}>{view === "new" ? "Todos os vídeos já foram editados. Importe um lote novo." : "Importe vídeos para começar."}<div className="mt-3"><button className="btn btn-primary" onClick={() => go("importar")}>Ir para Importação</button></div></Empty> : (
          <div className="space-y-5">
          {groups.map(([batch, vids]) => (
          <div key={batch}>
            <div className="mb-2 flex flex-wrap items-center gap-3 border-b border-line pb-1.5">
              <span className="font-semibold text-[11px] text-neon">{batch}</span>
              <span className="text-[11px] text-muted">{vids.length} vídeo(s)</span>
              <button className="btn !py-0.5 !text-[10px]" onClick={() => setSel(new Set(vids.map((v) => v.id)))}>Selecionar lote</button>
            </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5 2xl:grid-cols-7">
            {vids.map((v) => (
              <div key={v.id} className={`group relative overflow-hidden rounded-card border bg-panel2 transition ${sel.has(v.id) ? "border-neon shadow-neon" : "border-line hover:border-neon/50"}`}>
                <button className="block w-full" onClick={() => toggle(v.id)}>
                  <div className="relative aspect-[9/12] overflow-hidden bg-black">
                    {v.thumb && <img src={v.thumb} alt="" loading="lazy" className="h-full w-full object-cover opacity-90" />}
                    <span className="absolute left-1 top-1"><input type="checkbox" readOnly checked={sel.has(v.id)} /></span>
                    <span className="absolute bottom-1 right-1 bg-black/80 px-1 text-[11px] text-neon">{fmtDur(v.duration)}</span>
                    {v.has_cover && <span className="absolute bottom-1 left-1 bg-black/80 px-1 text-[10px] text-cyan-hud">capa ✓</span>}
                    {v.used && <span className="absolute right-1 top-1 bg-black/80 px-1 text-[10px] text-warn">já editado</span>}
                    {(v.status === "analyzing" || v.status === "queued") && <div className="sweep absolute inset-0" />}
                  </div>
                </button>
                <div className="space-y-1 p-2">
                  <div className="truncate text-[12px] text-neon-soft" title={v.filename}>{v.filename}</div>
                  <div className="flex items-center justify-between text-[10px] text-muted"><span>{v.width}×{v.height}</span><span>{v.aspect > 1 ? "16:9" : v.aspect < 0.7 ? "9:16" : "≈1:1"}</span></div>
                  <div className="flex items-center justify-between gap-1"><Status s={v.status} />{v.clips > 0 && <span className="text-[10px] text-cyan-hud">{v.clips} cortes</span>}</div>
                  <div className="flex gap-1 pt-1 opacity-70 group-hover:opacity-100">
                    <button className="btn flex-1 !px-1 !py-1 !text-[10px]" onClick={() => setDetail(v)}>Análise</button>
                    <label className="btn !px-1.5 !py-1 !text-[10px]" title={v.has_cover ? "Trocar capa" : "Adicionar capa"}>🖼
                      <input type="file" hidden accept="image/*" onChange={async (e) => {
                        const f = e.target.files?.[0]; if (!f) return;
                        const fd = new FormData(); fd.append("file", f);
                        try { await api.form(`/api/videos/${v.id}/cover`, fd); toast("Capa salva — renderize o corte de novo para aplicar"); reload(); }
                        catch (err: any) { toast(err.message, "err"); }
                      }} /></label>
                    <button className="btn btn-danger !px-2 !py-1 !text-[10px]" onClick={() => del(v)}>✕</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
          </div>
          ))}
          </div>
        )}
      </Panel>
      {detail && <AnalysisModal video={detail} onClose={() => setDetail(null)} />}
    </div>
  );
}

function AnalysisModal({ video, onClose }: { video: Video; onClose: () => void }) {
  const [data] = usePoll(() => api.get<any>(`/api/videos/${video.id}/analysis`), 0);
  const [clips, reloadClips] = usePoll(() => api.get<Clip[]>(`/api/clips?video_id=${video.id}`), 3000);
  const toast = useToast();
  const vref = useRef<HTMLVideoElement>(null);
  const [range, setRange] = useState<[number, number]>([0, Math.min(30, video.duration)]);
  const a = data?.analysis;
  const energy = (a?.energy || []).map((e: number, i: number) => ({ t: +(i * (a.hop || 0.5)).toFixed(1), e }));
  const addClip = async () => {
    try { await api.post("/api/clips", { video_id: video.id, start: range[0], end: range[1] }); toast("Corte criado"); reloadClips(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <Modal open onClose={onClose} title={`Análise — ${video.filename}`} wide>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-4">
          <video ref={vref} src={`/media/video/${video.id}`} controls className="max-h-[340px] w-full bg-black" />
          {!a ? <div className="text-muted">Vídeo ainda não analisado.</div> : (
            <>
              <div className="h-28">
                <ResponsiveContainer>
                  <BarChart data={energy} barCategoryGap={0} onClick={(e: any) => { if (e?.activeLabel != null && vref.current) vref.current.currentTime = e.activeLabel; }}>
                    <XAxis dataKey="t" tick={{ fill: "#76857b", fontSize: 10 }} interval={Math.ceil(energy.length / 12)} />
                    <YAxis hide domain={[0, 1]} />
                    <Tooltip contentStyle={{ background: "#0c100e", border: "1px solid #1d2622" }} labelFormatter={(l) => `${l}s`} formatter={(v: number) => [v.toFixed(2), "energia"]} />
                    <Bar dataKey="e" fill="#39FF14" fillOpacity={0.6} />
                    {(a.scenes || []).slice(0, 80).map((s: number) => <ReferenceLine key={s} x={+((Math.round(s / (a.hop || 0.5)) * (a.hop || 0.5)).toFixed(1))} stroke="#22e4ff" strokeOpacity={0.5} />)}
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="text-[11px] text-muted">Barras = energia do áudio · linhas azuis = mudanças de cena ({a.scenes?.length || 0}) · clique para posicionar o vídeo</div>
              <div className="max-h-48 overflow-y-auto rounded-ctl border border-line bg-black/50 p-2 text-[12px]">
                {a.transcript ? a.transcript.map((s: any, i: number) => (
                  <button key={i} className="block w-full text-left hover:text-neon" onClick={() => vref.current && (vref.current.currentTime = s.s)}>
                    <span className="text-cyan-hud">[{fmtDur(s.s)}]</span> {s.text}
                  </button>
                )) : <span className="text-muted">Sem transcrição {a.transcript_error ? `(${a.transcript_error})` : "(vídeo sem fala ou Whisper desativado)"}.</span>}
              </div>
            </>
          )}
        </div>
        <div className="space-y-3">
          <Panel title="Novo corte manual">
            <div className="grid grid-cols-2 gap-2">
              <Field label="Início (s)"><input type="number" step={0.1} className="inp" value={range[0]} onChange={(e) => setRange([Number(e.target.value), range[1]])} /></Field>
              <Field label="Fim (s)"><input type="number" step={0.1} className="inp" value={range[1]} onChange={(e) => setRange([range[0], Number(e.target.value)])} /></Field>
            </div>
            <div className="mt-2 flex gap-2">
              <button className="btn flex-1" onClick={() => vref.current && setRange([+vref.current.currentTime.toFixed(1), range[1]])}>⇤ Início aqui</button>
              <button className="btn flex-1" onClick={() => vref.current && setRange([range[0], +vref.current.currentTime.toFixed(1)])}>Fim aqui ⇥</button>
            </div>
            <button className="btn btn-primary mt-2 w-full" onClick={addClip}>＋ Criar corte ({(range[1] - range[0]).toFixed(1)}s)</button>
          </Panel>
          <div className="lbl">Cortes deste vídeo</div>
          {(clips || []).map((c) => (
            <button key={c.id} onClick={() => vref.current && (vref.current.currentTime = c.start)} className="block w-full rounded-ctl border border-line p-2 text-left text-[12px] hover:border-neon/60">
              <div className="flex justify-between"><span className="text-neon">{fmtDur(c.start)}–{fmtDur(c.end)} ({c.duration.toFixed(0)}s)</span><Status s={c.status} /></div>
              <div className="mt-1 text-muted">{c.reason}</div>
              {c.headline && <div className="mt-1 text-neon-soft">“{c.headline}”</div>}
            </button>
          ))}
        </div>
      </div>
    </Modal>
  );
}
