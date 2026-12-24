import { useRef, useState } from "react";
import { FolderInput, Layers, UploadCloud } from "lucide-react";
import { useApp } from "../App";
import { api, uploadWithProgress, Video } from "../services/api";
import { Empty, Field, Panel, Progress, Toggle, usePoll, useToast } from "../components/ui";

export default function Importer() {
  const { current, go } = useApp();
  const toast = useToast();
  const [autoAnalyze, setAutoAnalyze] = useState(false);
  const [upl, setUpl] = useState<{ name: string; p: number } | null>(null);
  const [folder, setFolder] = useState("");
  const [url, setUrl] = useState("");
  const [drag, setDrag] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const [videos, reload] = usePoll(() => current ? api.get<Video[]>(`/api/videos?profile_id=${current.id}`) : Promise.resolve([]), 3000, [current?.id]);

  if (!current) return <Empty title="Crie um perfil primeiro">Os vídeos são organizados por perfil.</Empty>;

  const report = (res: any[]) => {
    const ok = res.filter((r) => r.status === "imported").length, dup = res.filter((r) => r.status === "duplicate").length, err = res.filter((r) => r.status === "error");
    const caps = res.filter((r) => r.cover === true || r.cover === "adicionada").length;
    const parecidos = res.filter((r) => r.reason === "parecido").length;
    if (parecidos) toast(`${parecidos} vídeo(s) já estavam na biblioteca com outro nome — ignorados`, "info");
    toast(`${ok} importado(s)${caps ? ` · ${caps} com capa` : ""}${dup ? `, ${dup} duplicado(s) ignorado(s)` : ""}${err.length ? `, ${err.length} com erro` : ""}`, err.length && !ok ? "err" : "ok");
    reload();
  };
  const upload = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    const all: any[] = [];
    const d = new Date();
    const lote = `Lote ${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    for (let i = 0; i < arr.length; i += 5) {
      const batch = arr.slice(i, i + 5);
      const f = new FormData();
      f.append("profile_id", String(current.id)); f.append("analyze", String(autoAnalyze)); f.append("batch", lote);
      batch.forEach((x) => f.append("files", x));
      setUpl({ name: `${Math.min(i + 5, arr.length)}/${arr.length} — ${batch[0].name}`, p: 0 });
      try { all.push(...(await uploadWithProgress("/api/videos/upload", f, (p) => setUpl((u) => u && { ...u, p })))); }
      catch (e: any) { toast(String(e.message).slice(0, 200), "err"); }
    }
    setUpl(null); report(all);
  };
  const fromFolder = async () => {
    try { report(await api.post<any[]>("/api/videos/import-folder", { profile_id: current.id, folder, analyze: autoAnalyze })); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const fromUrl = async () => {
    try { report([await api.post("/api/videos/import-url", { profile_id: current.id, url, analyze: autoAnalyze })]); setUrl(""); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const all = videos || [];
  const list = all;
  const groups: [string, Video[]][] = [];
  for (const v of list) {
    const b = v.batch || "Importações antigas";
    const g = groups.find((x) => x[0] === b);
    g ? g[1].push(v) : groups.push([b, [v]]);
  }

  return (
    <div className="space-y-5">
      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title={`Enviar vídeos para ${current.name}`} icon={<UploadCloud size={15} />} className="xl:col-span-2">
          <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
            onClick={() => fileRef.current?.click()}
            className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-card border-2 border-dashed px-4 py-12 text-center transition ${drag ? "border-neon bg-neon/10" : "border-line2 hover:border-neon/60 hover:bg-panel2"}`}>
            <UploadCloud size={30} className="text-neon" /><div className="text-[15px] font-semibold text-ink">Arraste vídeos aqui ou clique para escolher</div>
            <div className="text-[12px] text-muted">MP4, MOV, MKV, WEBM, AVI… vários de uma vez · duplicados são detectados pelo conteúdo</div>
            <div className="text-[12px] text-ink2">Capa: envie junto uma imagem com o mesmo nome do vídeo (video1.mp4 + video1.jpg ou video1_capa.png)</div>
            <input ref={fileRef} type="file" multiple accept="video/*,image/*,.mkv,.mov" hidden onChange={(e) => e.target.files && upload(e.target.files)} />
          </div>
          {upl && <div className="mt-3"><div className="mb-1 text-[12px] text-neon-soft">Enviando {upl.name}</div><Progress value={upl.p} /></div>}
          <div className="mt-3"><Toggle checked={autoAnalyze} onChange={setAutoAnalyze} label="Analisar com IA logo após importar (cenas, áudio, transcrição e cortes sugeridos)" /></div>
        </Panel>
        <Panel title="Outras fontes" icon={<FolderInput size={15} />}>
          <div className="space-y-3">
            <Field label="Pasta do computador" hint="Ex.: C:\Users\voce\Videos\dino — importa todos os vídeos (com subpastas). Imagens com o mesmo nome do vídeo viram a capa.">
              <div className="flex gap-2"><input className="inp" value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="C:\..." /><button className="btn" disabled={!folder} onClick={fromFolder}>Importar</button></div>
            </Field>
            <Field label="URL direta de arquivo" hint="Link direto para .mp4 de fonte autorizada (seu Drive/CDN, bancos livres). Páginas de redes sociais e conteúdo protegido não são baixados.">
              <div className="flex gap-2"><input className="inp" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…/video.mp4" /><button className="btn" disabled={!url} onClick={fromUrl}>Baixar</button></div>
            </Field>
            <p className="text-[11px] text-muted">Vídeo já editado? Crie a pasta <b>Vídeos\Cortex Clips - prontos</b> e salve nela o seu .mp4 (e, se quiser, a legenda num .txt com o mesmo nome). Ele entra sem ser editado de novo e vira um post do TikTok esperando a sua confirmação no Calendário.</p>
            <p className="text-[11px] text-muted">Também é possível enviar pela extensão do Chrome (pasta <b>browser_extension</b>).</p>
          </div>
        </Panel>
      </div>

      <Panel title="Importações recentes" icon={<Layers size={15} />} right={<button className="btn" onClick={() => go("biblioteca")}>Abrir biblioteca →</button>}>
        {groups.length === 0 ? <Empty title="Nenhum vídeo ainda">Os vídeos enviados aparecem aqui agrupados por lote.</Empty> : (
          <div className="divide-y divide-line">
            {groups.slice(0, 8).map(([batch, vids]) => {
              const novos = vids.filter((v) => !v.used).length;
              return (
                <div key={batch} className="flex flex-wrap items-center gap-3 py-2.5">
                  <div className="flex -space-x-2">{vids.slice(0, 4).map((v) => v.thumb ? <img key={v.id} src={v.thumb} alt="" className="h-9 w-9 rounded-md border border-void object-cover" /> : null)}</div>
                  <div className="min-w-0 flex-1"><div className="truncate text-[13px] font-medium text-ink">{batch}</div>
                    <div className="text-[12px] text-ink2">{vids.length} vídeo(s) · {vids.filter((v) => v.has_cover).length} com capa · {novos} novo(s)</div></div>
                  {novos > 0 && <button className="btn" onClick={() => go("biblioteca")}>Processar {novos} novo(s)</button>}
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
