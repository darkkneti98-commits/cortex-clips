import { useEffect, useState } from "react";
import { api } from "../services/api";
import { Field, JarvisConsole, Panel, Seg, Toggle, usePoll, useToast } from "../components/ui";

export default function SystemPage() {
  const toast = useToast();
  const [s, reload] = usePoll(() => api.get<any>("/api/system/settings"), 0);
  const [st] = usePoll(() => api.get<any>("/api/system/status"), 5000);
  const [f, setF] = useState<any>({});
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [showTok, setShowTok] = useState(false);
  useEffect(() => { if (s) setF(s); }, [s]);
  const save = async (extra: any = {}) => {
    try { await api.put("/api/system/settings", { values: { ...f, ...extra, ...(key ? { ai_key: key } : {}) } }); setKey(""); toast("Configurações salvas"); reload(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const test = async () => { try { await save(); const r = await api.post<any>("/api/system/ai/test"); toast(`IA respondeu: ${JSON.stringify(r.response)}`); } catch (e: any) { toast(e.message, "err"); } };
  const loadModels = async () => { try { setModels(await api.get<string[]>("/api/system/ai/models")); } catch (e: any) { toast(e.message, "err"); } };
  const backup = async () => { const r = await api.post<any>("/api/system/backup"); toast(r.file ? `Backup: ${r.file}` : "Backup indisponível", r.file ? "ok" : "err"); };

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="Inteligência artificial (textos e escolha de cortes)">
        <div className="space-y-3">
          <Seg value={f.ai_provider || "none"} onChange={(v) => setF({ ...f, ai_provider: v, ai_model: v === "gemini" ? "gemini-flash-latest" : v === "openai" ? "gpt-4o-mini" : f.ai_model })}
            options={[{ v: "none", l: "Sem IA (regras)" }, { v: "gemini", l: "Google Gemini" }, { v: "openai", l: "OpenAI / compatível" }]} />
          {f.ai_provider === "gemini" && <p className="text-[12px] text-muted">Gemini tem camada gratuita com limites diários. Crie a chave em aistudio.google.com → “Get API key”.</p>}
          {f.ai_provider === "openai" && <p className="text-[12px] text-muted">Funciona com OpenAI (pago por uso), Groq/OpenRouter, ou <b>Ollama local grátis</b> (URL http://localhost:11434/v1, sem chave).</p>}
          {f.ai_provider !== "none" && <>
            <Field label={`Chave da API ${s?.ai_key_preview ? `(atual: ${s.ai_key_preview})` : ""}`}><input className="inp" type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="cole aqui para salvar/trocar" /></Field>
            {f.ai_provider === "openai" && <Field label="URL base"><input className="inp" value={f.ai_base_url || ""} onChange={(e) => setF({ ...f, ai_base_url: e.target.value })} /></Field>}
            <Field label="Modelo"><div className="flex gap-2">
              <input className="inp" list="models" value={f.ai_model || ""} onChange={(e) => setF({ ...f, ai_model: e.target.value })} />
              <datalist id="models">{models.map((m) => <option key={m} value={m} />)}</datalist>
              <button className="btn" onClick={loadModels}>Listar</button></div></Field>
          </>}
          <div className="flex gap-2"><button className="btn btn-primary" onClick={() => save()}>Salvar</button>{f.ai_provider !== "none" && <button className="btn" onClick={test}>Testar conexão</button>}</div>
        </div>
      </Panel>

      <Panel title="Processamento e automação">
        <div className="space-y-3">
          <Toggle checked={!!f.whisper_enabled} onChange={(v) => setF({ ...f, whisper_enabled: v })} label="Transcrever falas com Whisper local (legendas + cortes inteligentes)" />
          <Field label="Qualidade padrão"><Seg value={String(f.default_quality || "1080")} onChange={(v) => setF({ ...f, default_quality: v })} options={[{ v: "480", l: "480p" }, { v: "720", l: "720p" }, { v: "1080", l: "1080p" }]} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Autopiloto a cada (min)"><input type="number" min={2} className="inp" value={f.autopilot_interval_min || 10} onChange={(e) => setF({ ...f, autopilot_interval_min: Number(e.target.value) })} /></Field>
            <Field label="Coletar métricas a cada (min)"><input type="number" min={30} className="inp" value={f.metrics_interval_min || 180} onChange={(e) => setF({ ...f, metrics_interval_min: Number(e.target.value) })} /></Field>
            <Field label="Versão Graph API (Meta)"><input className="inp" value={f.graph_version || "v25.0"} onChange={(e) => setF({ ...f, graph_version: e.target.value })} /></Field>
          </div>
          <Toggle checked={!!f.backup_daily} onChange={(v) => setF({ ...f, backup_daily: v })} label="Backup diário automático (03:17)" />
          <p className="text-[11px] text-muted">Os intervalos novos valem na hora.</p>
          <div className="flex flex-wrap gap-2"><button className="btn btn-primary" onClick={() => save()}>Salvar</button><button className="btn" onClick={backup}>Fazer backup agora</button>
</div>
        </div>
      </Panel>

      <Panel title="Diagnóstico">
        <div className="grid grid-cols-2 gap-2 text-[12px]">
          {[["FFmpeg", st?.ffmpeg], ["Whisper (faster-whisper)", st?.whisper], ["PySceneDetect", st?.scenedetect], ["OpenCV", st?.opencv], ["IA configurada", st?.ai]].map(([l, ok]) => (
            <div key={l as string} className="flex justify-between rounded-ctl border border-line px-2 py-1.5"><span>{l}</span><span className={ok ? "text-neon" : "text-danger"}>{ok ? "OK" : "AUSENTE"}</span></div>))}
          <div className="col-span-2 rounded-ctl border border-line px-2 py-1.5 text-muted">Fuso: {st?.timezone} · Workers de render: {st?.workers} · {st?.os}</div>
          <div className="col-span-2 rounded-ctl border border-line px-2 py-1.5">
            <div className="flex items-center justify-between"><span className="text-muted">Token de acesso (para a extensão do Chrome)</span><button className="btn !py-0.5" onClick={() => setShowTok(!showTok)}>{showTok ? "Ocultar" : "Mostrar"}</button></div>
            {showTok && <code className="mt-1 block select-all break-all text-neon">{api.token()}</code>}
          </div>
        </div>
      </Panel>

      <div className="xl:col-span-2"><JarvisConsole height="h-64" /></div>
    </div>
  );
}
