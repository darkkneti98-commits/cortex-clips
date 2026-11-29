import { useEffect, useMemo, useRef, useState } from "react";
import { useApp } from "../App";
import { api, Clip, fmtDur, Template } from "../services/api";
import { Empty, Field, JarvisConsole, Modal, Panel, Progress, Seg, Status, Toggle, useDebounced, usePoll, useToast } from "../components/ui";

const LAYOUTS = [{ v: "post", l: "Post" }, { v: "png", l: "PNG próprio" }, { v: "blur", l: "Fundo blur" }, { v: "crop", l: "Recorte 9:16" }];
const BG_PRESETS: [string, string, string][] = [["Branco", "#FFFFFF", "#0F1419"], ["Preto", "#000000", "#FFFFFF"], ["Grafite", "#15181C", "#E7E9EA"], ["Creme", "#F6F0E4", "#2B2118"]];

export default function Editor() {
  const { current, go } = useApp();
  const toast = useToast();
  const [templates, reloadTpl] = usePoll(() => current ? api.get<Template[]>(`/api/templates?profile_id=${current.id}`) : Promise.resolve([]), 0, [current?.id]);
  const [clips, reloadClips] = usePoll(() => current ? api.get<Clip[]>(`/api/clips?profile_id=${current.id}`) : Promise.resolve([]), 2500, [current?.id]);
  const [status] = usePoll(() => api.get<any>("/api/system/status"), 3000);
  const [tplId, setTplId] = useState<number | null>(null);
  const [params, setParams] = useState<Record<string, any> | null>(null);
  const [tab, setTab] = useState<"gerador" | "editor">("gerador");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState("all");
  const [batchF, setBatchF] = useState("");
  const [edit, setEdit] = useState<Clip | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [pngs, reloadPngs] = usePoll(() => api.get<{ path: string; name: string }[]>("/api/assets?kind=template"), 0);
  const [music, reloadMusic] = usePoll(() => api.get<{ path: string; name: string }[]>("/api/assets?kind=music"), 0);
  const [coversList, reloadCovers] = usePoll(() => api.get<{ path: string; name: string }[]>("/api/assets?kind=cover"), 0);

  useEffect(() => {
    if (!templates?.length) return;
    const t = templates.find((x) => x.id === tplId) || templates.find((x) => x.id === current?.default_template_id) || templates[0];
    setTplId(t.id); setParams({ ...t.params, layout: t.layout });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [templates]);

  const list = clips || [];
  const batches = [...new Set(list.map((c) => c.batch || "Importações antigas"))];
  const shown = list.filter((c) => !batchF || (c.batch || "Importações antigas") === batchF).filter((c) => filter === "all" || (filter === "ready" ? c.status === "rendered" : filter === "todo" ? ["suggested", "approved", "error"].includes(c.status) : ["queued", "rendering"].includes(c.status)));
  const previewClip = list.find((c) => sel.has(c.id)) || list[0];
  const dparams = useDebounced(params, 450);
  useEffect(() => {
    if (!dparams || !current) return;
    let url: string | null = null;
    api.blob("/api/templates/preview", { params: dparams, clip_id: previewClip?.id, profile_id: current.id })
      .then((b) => { url = URL.createObjectURL(b); setPreviewUrl((old) => { if (old) URL.revokeObjectURL(old); return url; }); })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dparams, previewClip?.id, current?.id]);

  if (!current) return <Empty title="Crie um perfil primeiro" />;
  const P = params || {};
  const set = (k: string, v: any) => setParams((p) => ({ ...p!, [k]: v }));
  const setSub = (g: string, k: string, v: any) => setParams((p) => ({ ...p!, [g]: { ...(p![g] || {}), [k]: v } }));
  const tpl = templates?.find((t) => t.id === tplId);

  const saveTpl = async (asNew = false) => {
    try {
      const body = { profile_id: current.id, name: asNew ? (prompt("Nome do novo template:", `${tpl?.name || "Template"} (cópia)`) || "") : tpl?.name, layout: P.layout, params: P };
      if (asNew && !body.name) return;
      const t = asNew || !tpl ? await api.post<Template>("/api/templates", body) : await api.put<Template>(`/api/templates/${tpl.id}`, body);
      setTplId(t.id); reloadTpl(); toast("Template salvo");
    } catch (e: any) { toast(e.message, "err"); }
  };
  const makeDefault = async () => {
    if (!tpl) return;
    await api.put(`/api/profiles/${current.id}`, { ...current, default_template_id: tpl.id }); toast("Template padrão do perfil atualizado");
  };
  const uploadAsset = async (kind: "template" | "music" | "cover", f?: File) => {
    if (!f) return;
    const fd = new FormData(); fd.append("kind", kind); fd.append("file", f);
    try {
      const r = await api.form<{ path: string }>("/api/assets/upload", fd);
      if (kind === "cover") { reloadCovers(); setParams((p) => ({ ...p!, default_cover: r.path, use_cover: true })); toast("Capa padrão definida — clique em Salvar no template"); }
      else if (kind === "template") { reloadPngs(); setParams((p) => ({ ...p!, layout: "png", png_path: r.path, png_box: null })); }
      else { reloadMusic(); setSub("audio", "music_path", r.path); }
    } catch (e: any) { toast(e.message, "err"); }
  };
  const process = async (ids: number[]) => {
    if (!ids.length) return toast("Selecione cortes", "err");
    // salva o template com os ajustes atuais antes de processar
    if (tpl) await api.put(`/api/templates/${tpl.id}`, { profile_id: tpl.profile_id ?? current.id, name: tpl.name, layout: P.layout, params: P });
    await api.post("/api/clips/render", { ids, template_id: tplId });
    reloadTpl();
    toast(`${ids.length} corte(s) na fila de renderização`, "info"); reloadClips();
  };
  const pending = list.filter((c) => ["queued", "rendering"].includes(c.status));
  const overall = list.length ? list.filter((c) => c.status === "rendered").length / list.length : 0;
  const ids = [...sel];

  return (
    <div className="grid gap-5 xl:grid-cols-[420px_minmax(0,1fr)]">
      {/* ------------------------------------------------ coluna gerador */}
      <div className="space-y-4">
        <div className="hud flex gap-1 p-1">
          {(["gerador", "editor"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)} className={`flex-1 rounded-[7px] py-2 text-[13px] font-semibold ${tab === t ? "bg-neon/10 text-neon ring-1 ring-neon/40" : "text-muted"}`}>{t === "gerador" ? "Template e renderização" : "Ajustar cortes"}</button>
          ))}
        </div>
        {tab === "gerador" ? (
          <>
            <Panel title="Template" right={<div className="flex gap-1"><button className="btn !px-2 !py-1" onClick={() => saveTpl(false)}>Salvar</button><button className="btn !px-2 !py-1" onClick={() => saveTpl(true)}>Duplicar</button></div>}>
              <div className="space-y-3">
                <div className="flex gap-2">
                  <select className="inp" value={tplId ?? ""} onChange={(e) => { const t = templates!.find((x) => x.id === Number(e.target.value))!; setTplId(t.id); setParams({ ...t.params, layout: t.layout }); }}>
                    {(templates || []).map((t) => <option key={t.id} value={t.id}>{t.id === current.default_template_id ? "★ " : ""}{t.name}</option>)}
                  </select>
                  <button className="btn !px-2" title="Definir como padrão do perfil" onClick={makeDefault}>★</button>
                </div>
                <Seg value={P.layout || "post"} onChange={(v) => set("layout", v)} options={LAYOUTS as any} />
                <div className="mx-auto aspect-[9/16] w-full max-w-[250px] overflow-hidden border border-neon/40 bg-black shadow-neon">
                  {previewUrl ? <img src={previewUrl} alt="Prévia do template" className="h-full w-full object-contain" /> : <div className="flex h-full items-center justify-center text-muted">gerando prévia…</div>}
                </div>
                <div className="text-center text-[11px] text-muted">Prévia com {previewClip ? `o corte #${previewClip.id}` : "área de exemplo"}</div>
              </div>
            </Panel>

            <Panel title="Posicionamento">
              <div className="space-y-3">
                <Field label={`Offset vertical: ${P.offset_y ?? 0}px`}><input type="range" min={-700} max={700} step={2} value={P.offset_y ?? 0} onChange={(e) => set("offset_y", Number(e.target.value))} /></Field>
                <Field label={`Largura do vídeo: ${P.video_scale ?? 100}%`}><input type="range" min={40} max={100} value={P.video_scale ?? 100} onChange={(e) => set("video_scale", Number(e.target.value))} /></Field>
                {P.layout !== "crop" && <Seg value={P.fill_mode || "fit"} onChange={(v) => set("fill_mode", v)} options={[{ v: "fit", l: "Moldura (vídeo inteiro)" }, { v: "fill", l: "Sem bordas (preencher)" }]} />}
                {P.fill_mode === "fill" && <Seg value={P.fill_ratio || "4:5"} onChange={(v) => set("fill_ratio", v)} options={["1:1", "4:5", "3:4", "9:16"].map((v) => ({ v, l: v }))} />}
              </div>
            </Panel>

            {P.layout === "post" && (
              <Panel title="Cor e textos do template">
                <div className="space-y-3">
                  <div className="flex flex-wrap gap-1.5">
                    {BG_PRESETS.map(([n, bg, tx]) => <button key={n} className={`btn !py-1 ${P.bg_color === bg ? "!border-neon !text-neon" : ""}`} onClick={() => setParams((p) => ({ ...p!, bg_color: bg, text_color: tx }))}><span className="h-3 w-3 border border-white/30" style={{ background: bg }} />{n}</button>)}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <Field label="Fundo (hex)"><div className="flex gap-1"><input className="inp" value={P.bg_color || ""} onChange={(e) => set("bg_color", e.target.value)} /><input type="color" className="h-[34px] w-10 rounded-ctl border border-line bg-black" value={P.bg_color || "#ffffff"} onChange={(e) => set("bg_color", e.target.value)} /></div></Field>
                    <Field label="Texto (hex)"><div className="flex gap-1"><input className="inp" value={P.text_color || ""} onChange={(e) => set("text_color", e.target.value)} /><input type="color" className="h-[34px] w-10 rounded-ctl border border-line bg-black" value={P.text_color || "#000000"} onChange={(e) => set("text_color", e.target.value)} /></div></Field>
                    <Field label="Nome exibido"><input className="inp" value={P.display_name || ""} placeholder={current.name} onChange={(e) => set("display_name", e.target.value)} /></Field>
                    <Field label="@ exibido"><input className="inp" value={P.handle || ""} placeholder={current.username || "usuario"} onChange={(e) => set("handle", e.target.value)} /></Field>
                  </div>
                  <Field label="Frase padrão (quando o corte não tiver frase)"><textarea className="inp h-16" value={P.headline || ""} onChange={(e) => set("headline", e.target.value)} /></Field>
                  <Field label={`Tamanho da frase: ${P.headline_size ?? 46}`}><input type="range" min={30} max={72} value={P.headline_size ?? 46} onChange={(e) => set("headline_size", Number(e.target.value))} /></Field>
                  <div className="grid grid-cols-2"><Toggle checked={P.verified !== false} onChange={(v) => set("verified", v)} label="Selo verificado" /><Toggle checked={P.show_avatar !== false} onChange={(v) => set("show_avatar", v)} label="Mostrar logo" /></div>
                </div>
              </Panel>
            )}
            {P.layout === "png" && (
              <Panel title="Template PNG">
                <div className="space-y-2">
                  <select className="inp" value={P.png_path || ""} onChange={(e) => setParams((p) => ({ ...p!, png_path: e.target.value, png_box: null }))}>
                    <option value="">— escolha —</option>
                    {(pngs || []).map((f) => <option key={f.path} value={f.path}>{f.name}</option>)}
                  </select>
                  <label className="btn w-full">Enviar PNG 1080×1920<input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => uploadAsset("template", e.target.files?.[0])} /></label>
                  <p className="text-[11px] text-muted">Deixe a área do vídeo TRANSPARENTE no PNG: ela é detectada automaticamente. Sem transparência, o vídeo é colocado por cima usando o offset.</p>
                </div>
              </Panel>
            )}

            <Panel title="Capa dos Reels">
              <div className="space-y-2">
                <Toggle checked={P.use_cover !== false} onChange={(v) => set("use_cover", v)} label="Usar capa (Instagram e Facebook mostram essa imagem no perfil)" />
                <div className="flex gap-3">
                  <div className="aspect-[9/16] w-20 shrink-0 overflow-hidden rounded-ctl border border-line bg-black">
                    {P.default_cover ? <img src={`/media/cover/${String(P.default_cover).split(/[\\/]/).pop()}`} alt="Capa padrão" className="h-full w-full object-cover" /> :
                      <div className="flex h-full items-center justify-center p-1 text-center text-[10px] text-muted">sem capa padrão</div>}
                  </div>
                  <div className="min-w-0 flex-1 space-y-2">
                    <select className="inp" value={P.default_cover || ""} onChange={(e) => set("default_cover", e.target.value)}>
                      <option value="">Sem capa padrão</option>
                      {(coversList || []).map((c) => <option key={c.path} value={c.path}>{c.name}</option>)}
                    </select>
                    <label className="btn w-full">Enviar capa padrão<input type="file" hidden accept="image/*" onChange={(e) => uploadAsset("cover", e.target.files?.[0])} /></label>
                  </div>
                </div>
                <p className="text-[11px] text-muted">A capa padrão vale para todos os vídeos deste template. Vídeo importado com capa própria (mesmo nome do arquivo) usa a dele.</p>
              </div>
            </Panel>

            <Panel title="Legendas e textos">
              <div className="space-y-3">
                <Toggle checked={P.subtitles?.enabled !== false} onChange={(v) => setSub("subtitles", "enabled", v)} label="Legendas automáticas (Whisper)" />
                <Seg value={P.subtitles?.style || "highlight"} onChange={(v) => setSub("subtitles", "style", v)} options={[{ v: "classic", l: "Branca/contorno" }, { v: "highlight", l: "Destaque amarelo" }, { v: "viral", l: "Viral" }]} />
                <Seg value={P.subtitles?.position || "bottom"} onChange={(v) => setSub("subtitles", "position", v)} options={[{ v: "bottom", l: "Inferior" }, { v: "center", l: "Centro" }, { v: "top", l: "Superior" }]} />
                <div className="grid grid-cols-2 gap-2">
                  <Field label={`Tamanho: ${P.subtitles?.size ?? 64}`}><input type="range" min={36} max={110} value={P.subtitles?.size ?? 64} onChange={(e) => setSub("subtitles", "size", Number(e.target.value))} /></Field>
                  <Field label="Palavras por vez"><input type="number" min={1} max={8} className="inp" value={P.subtitles?.words_per_line ?? 3} onChange={(e) => setSub("subtitles", "words_per_line", Number(e.target.value))} /></Field>
                  <Field label="Cor de destaque"><input type="color" className="h-[34px] w-full rounded-ctl border border-line bg-black" value={P.subtitles?.highlight_color || "#FFE600"} onChange={(e) => setSub("subtitles", "highlight_color", e.target.value)} /></Field>
                  <div className="pt-5"><Toggle checked={!!P.subtitles?.uppercase} onChange={(v) => setSub("subtitles", "uppercase", v)} label="MAIÚSCULAS" /></div>
                </div>
                <Field label="Introdução (primeiros 3s)"><input className="inp" value={P.intro_text || ""} onChange={(e) => set("intro_text", e.target.value)} placeholder="VOCÊ LEMBRA DISSO?" /></Field>
                <Field label="Chamada final (últimos 3s)"><input className="inp" value={P.cta_text || ""} onChange={(e) => set("cta_text", e.target.value)} placeholder={`Siga @${current.username || "perfil"}`} /></Field>
              </div>
            </Panel>

            <Panel title="Marca, áudio e efeitos">
              <div className="space-y-2">
                <Toggle checked={!!P.logo?.enabled} onChange={(v) => setSub("logo", "enabled", v)} label={`Marca d'água com logo ${current.logo_url ? "" : "(envie o logo no perfil)"}`} />
                {P.logo?.enabled && (
                  <div className="grid grid-cols-3 gap-2">
                    <select className="inp col-span-3" value={P.logo?.position || "top-right"} onChange={(e) => setSub("logo", "position", e.target.value)}>
                      <option value="top-right">Canto superior direito</option><option value="top-left">Canto superior esquerdo</option><option value="bottom-right">Canto inferior direito</option><option value="bottom-left">Canto inferior esquerdo</option>
                    </select>
                    <Field label={`Tamanho ${P.logo?.size ?? 14}%`}><input type="range" min={5} max={35} value={P.logo?.size ?? 14} onChange={(e) => setSub("logo", "size", Number(e.target.value))} /></Field>
                    <Field label={`Opacidade ${Math.round((P.logo?.opacity ?? 0.85) * 100)}%`}><input type="range" min={10} max={100} value={Math.round((P.logo?.opacity ?? 0.85) * 100)} onChange={(e) => setSub("logo", "opacity", Number(e.target.value) / 100)} /></Field>
                  </div>
                )}
                <Toggle checked={P.audio?.enhance !== false} onChange={(v) => setSub("audio", "enhance", v)} label="Melhorar áudio (normalização -14 LUFS)" />
                <Toggle checked={P.audio?.denoise !== false} onChange={(v) => setSub("audio", "denoise", v)} label="Redução de ruído" />
                <Toggle checked={!!P.audio?.mute_original} onChange={(v) => setSub("audio", "mute_original", v)} label="Silenciar áudio original" />
                <div className="flex gap-2">
                  <select className="inp" value={P.audio?.music_path || ""} onChange={(e) => setSub("audio", "music_path", e.target.value)}>
                    <option value="">Sem música de fundo</option>
                    {(music || []).map((m) => <option key={m.path} value={m.path}>♪ {m.name}</option>)}
                  </select>
                  <label className="btn !px-2" title="Importar música (use apenas faixas com licença)">⇪<input type="file" hidden accept="audio/*" onChange={(e) => uploadAsset("music", e.target.files?.[0])} /></label>
                </div>
                {P.audio?.music_path && <Field label={`Volume da música ${Math.round((P.audio?.music_volume ?? 0.15) * 100)}%`}><input type="range" min={0} max={100} value={Math.round((P.audio?.music_volume ?? 0.15) * 100)} onChange={(e) => setSub("audio", "music_volume", Number(e.target.value) / 100)} /></Field>}
                <Toggle checked={P.effects?.fade !== false} onChange={(v) => setSub("effects", "fade", v)} label="Fade no final (o início fica limpo para virar a capa)" />
                {(P.layout === "crop" || P.layout === "blur") && <>
                  <Toggle checked={P.effects?.face_tracking !== false} onChange={(v) => setSub("effects", "face_tracking", v)} label="Rastrear rostos (enquadramento inteligente)" />
                  <Seg value={P.effects?.zoom || "none"} onChange={(v) => setSub("effects", "zoom", v)} options={[{ v: "none", l: "Sem zoom" }, { v: "slow", l: "Zoom lento" }, { v: "punch", l: "Zoom forte" }]} />
                </>}
                <Field label="Qualidade de saída"><Seg value={String(P.quality || "1080")} onChange={(v) => set("quality", v)} options={[{ v: "480", l: "480p" }, { v: "720", l: "720p" }, { v: "1080", l: "1080p HD" }]} /></Field>
              </div>
            </Panel>
          </>
        ) : (
          <Panel title="Editor de cortes">
            <p className="text-[13px] text-muted">Clique em qualquer corte à direita para ajustar início/fim, frase do topo, posição e regras específicas daquele vídeo. Os ajustes individuais têm prioridade sobre o template.</p>
            <button className="btn mt-3 w-full" onClick={() => go("importar")}>⇩ Importar mais vídeos</button>
          </Panel>
        )}
      </div>

      {/* ------------------------------------------------ coluna fila */}
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="hud px-4 py-3"><div className="lbl">⚡ Velocidade atual</div><div className="font-mono font-semibold text-xl text-neon">{status?.speed_per_min ?? 0} <span className="text-xs">vídeos/min</span></div></div>
          <div className="hud px-4 py-3"><div className="lbl">Na fila / renderizando</div><div className="font-mono font-semibold text-xl text-warn">{pending.length}</div></div>
          <div className="hud px-4 py-3"><div className="lbl">Progresso geral</div><div className="font-mono font-semibold text-xl text-neon">{Math.round(overall * 100)}%</div><Progress value={overall} className="mt-1" /></div>
        </div>
        <Panel title={`Cortes — ${current.name}`} right={
          <div className="flex flex-wrap items-center gap-2">
            <select className="inp !w-auto !py-1" value={batchF} onChange={(e) => { setBatchF(e.target.value); setSel(new Set()); }} aria-label="Lote">
              <option value="">Todos os lotes</option>{batches.map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
            <Seg value={filter} onChange={setFilter} options={[{ v: "all", l: "Todos" }, { v: "todo", l: "A fazer" }, { v: "busy", l: "Fila" }, { v: "ready", l: "Prontos" }]} />
            <button className="btn" onClick={() => setSel(sel.size === shown.length && shown.length ? new Set() : new Set(shown.map((c) => c.id)))}>Marcar todos</button>
            <button className="btn" disabled={!pending.length} onClick={async () => { await api.post("/api/jobs/pause", { paused: !status?.paused }); }}>{status?.paused ? "▶ Retomar" : "❚❚ Pausar"}</button>
          </div>}>
          {shown.length === 0 ? <Empty title="Nenhum corte">Importe vídeos e use “Analisar e cortar” ou “Usar inteiros”.</Empty> : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6">
              {shown.map((c) => (
                <div key={c.id} className={`overflow-hidden rounded-card border bg-panel2 transition ${sel.has(c.id) ? "border-neon shadow-neon" : "border-line hover:border-neon/50"}`}>
                  <button className="relative block aspect-[9/16] w-full overflow-hidden bg-black" onClick={() => setSel((s) => { const n = new Set(s); n.has(c.id) ? n.delete(c.id) : n.add(c.id); return n; })}>
                    {(c.thumb || c.video_thumb) && <img src={c.thumb || c.video_thumb!} alt="" loading="lazy" className={`h-full w-full ${c.thumb ? "object-cover" : "object-contain opacity-60"}`} />}
                    <span className="absolute left-1 top-1"><input type="checkbox" readOnly checked={sel.has(c.id)} /></span>
                    <span className="absolute right-1 top-1 bg-black/80 px-1 text-[11px] text-neon">{c.duration.toFixed(0)}s</span>
                    {c.status === "rendering" && <div className="sweep absolute inset-0" />}
                    {c.score > 0 && c.status !== "rendered" && <span className="absolute bottom-1 left-1 bg-black/80 px-1 text-[10px] text-cyan-hud">score {c.score.toFixed(2)}</span>}
                  </button>
                  <div className="space-y-1.5 p-2">
                    <div className="flex items-center justify-between"><Status s={c.status} /><span className="text-[10px] text-muted">#{c.id}</span></div>
                    {["rendering", "queued"].includes(c.status) && <Progress value={c.progress} />}
                    <div className="truncate text-[11px] text-muted" title={c.video_name}>{fmtDur(c.start)}–{fmtDur(c.end)} · {c.video_name}</div>
                    {c.error && <div className="line-clamp-2 text-[10px] text-danger" title={c.error}>{c.error}</div>}
                    <div className="flex gap-1">
                      <button className="btn flex-1 !px-1 !py-1 !text-[10px]" onClick={() => setEdit(c)}>Editar</button>
                      {c.output_url && <a className="btn !px-1.5 !py-1 !text-[10px]" href={`/media/clip/${c.id}?download=true`} title="Baixar MP4">⇩</a>}
                      <button className="btn btn-danger !px-1.5 !py-1 !text-[10px]" onClick={async () => { if (confirm("Excluir corte?")) { await api.del(`/api/clips/${c.id}`); reloadClips(); } }}>✕</button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
            <span className="text-[12px] text-muted">{ids.length} selecionado(s) · template: <span className="text-neon-soft">{tpl?.name}</span></span>
            <div className="ml-auto flex flex-wrap gap-2">
              <button className="btn" disabled={!ids.length} onClick={() => go("conteudo")}>✎ Textos</button>
              <button className="btn btn-primary !px-6 !py-2.5 !text-[13px]" disabled={!ids.length} onClick={() => process(ids)}>Processar vídeos ({ids.length})</button>
            </div>
          </div>
        </Panel>
        <JarvisConsole height="h-40" />
      </div>
      {edit && <ClipEditor clip={edit} templates={templates || []} onClose={() => { setEdit(null); reloadClips(); }} />}
    </div>
  );
}

function ClipEditor({ clip, templates, onClose }: { clip: Clip; templates: Template[]; onClose: () => void }) {
  const toast = useToast();
  const vref = useRef<HTMLVideoElement>(null);
  const [c, setC] = useState(clip);
  const [view, setView] = useState<"source" | "output">(clip.output_url ? "output" : "source");
  const ov = c.overrides || {};
  const setOv = (k: string, v: any) => setC({ ...c, overrides: { ...ov, [k]: v } });
  const dur = useMemo(() => (c.end - c.start).toFixed(1), [c.start, c.end]);
  const save = async (render: boolean) => {
    try {
      await api.patch(`/api/clips/${c.id}`, { start: c.start, end: c.end, headline: c.headline, template_id: c.template_id, overrides: c.overrides, status: c.status === "suggested" ? "approved" : undefined });
      if (render) await api.post("/api/clips/render", { ids: [c.id] });
      toast(render ? "Salvo e enviado para renderização" : "Corte salvo"); onClose();
    } catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <Modal open onClose={onClose} title={`Editar corte #${c.id}`} wide>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div>
          <div className="mb-2"><Seg value={view} onChange={setView} options={[{ v: "source", l: "Vídeo original" }, ...(c.output_url ? [{ v: "output" as const, l: "Resultado renderizado" }] : [])]} /></div>
          {view === "source" ? (
            <video ref={vref} src={`/media/video/${c.video_id}#t=${c.start}`} controls className="max-h-[480px] w-full bg-black" onLoadedMetadata={() => vref.current && (vref.current.currentTime = c.start)} />
          ) : (
            <video src={c.output_url!} controls className="mx-auto max-h-[520px] bg-black" />
          )}
          {c.reason && <p className="mt-2 text-[12px] text-muted">Motivo da escolha: <span className="text-neon-soft">{c.reason}</span></p>}
        </div>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <Field label="Início (s)"><input type="number" step={0.1} className="inp" value={c.start} onChange={(e) => setC({ ...c, start: Number(e.target.value) })} /></Field>
            <Field label="Fim (s)"><input type="number" step={0.1} className="inp" value={c.end} onChange={(e) => setC({ ...c, end: Number(e.target.value) })} /></Field>
          </div>
          {view === "source" && <div className="flex gap-2">
            <button className="btn flex-1" onClick={() => vref.current && setC({ ...c, start: +vref.current.currentTime.toFixed(2) })}>⇤ Início aqui</button>
            <button className="btn flex-1" onClick={() => vref.current && setC({ ...c, end: +vref.current.currentTime.toFixed(2) })}>Fim aqui ⇥</button>
          </div>}
          <div className="text-[12px] text-muted">Duração: <span className="text-neon">{dur}s</span></div>
          <Field label="Frase do topo / título no vídeo"><textarea className="inp h-20" value={c.headline} onChange={(e) => setC({ ...c, headline: e.target.value })} placeholder="Deixe vazio para usar a frase padrão do template" /></Field>
          <Field label="Template"><select className="inp" value={c.template_id ?? ""} onChange={(e) => setC({ ...c, template_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Padrão do perfil</option>{templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
          <div className="rounded-ctl border border-line p-3">
            <span className="lbl">Ajustes só deste corte</span>
            <Field label={`Offset vertical: ${ov.offset_y ?? "template"}`}><input type="range" min={-700} max={700} step={2} value={ov.offset_y ?? 0} onChange={(e) => setOv("offset_y", Number(e.target.value))} /></Field>
            <Toggle checked={ov.subtitles?.enabled !== false} onChange={(v) => setOv("subtitles", { ...(ov.subtitles || {}), enabled: v })} label="Legendas neste corte" />
            <Toggle checked={!!ov.audio?.mute_original} onChange={(v) => setOv("audio", { ...(ov.audio || {}), mute_original: v })} label="Silenciar áudio original" />
            <button className="btn mt-2 w-full !text-[10px]" onClick={() => setC({ ...c, overrides: {} })}>Limpar ajustes individuais</button>
          </div>
          <div className="flex gap-2"><Status s={c.status} />{c.error && <span className="text-[11px] text-danger">{c.error.slice(0, 120)}</span>}</div>
          <div className="flex gap-2 pt-1">
            <button className="btn flex-1" onClick={() => save(false)}>Salvar</button>
            <button className="btn btn-primary flex-1" onClick={() => save(true)}>Salvar e renderizar</button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
