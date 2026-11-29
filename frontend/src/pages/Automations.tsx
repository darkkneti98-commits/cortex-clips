import { useEffect, useState } from "react";
import { Bot, ListChecks, Pause, Play, Power, RefreshCw } from "lucide-react";
import { useApp } from "../App";
import { api, Mode, Profile } from "../services/api";
import { Empty, Panel, Progress, Seg, Status, Toggle, usePoll, useToast } from "../components/ui";

const STAGES: [string, string, string][] = [
  ["analyze", "Analisar vídeos novos", "cenas, áudio e transcrição"],
  ["cut", "Sugerir cortes", "escolhe os melhores trechos"],
  ["render", "Renderizar", "aplica o template padrão em 9:16"],
  ["content", "Gerar textos", "título, legenda e hashtags"],
  ["schedule", "Agendar", "nos melhores horários"],
  ["publish", "Publicar sem aprovação", "se desligado, cada post espera você aprovar"],
];
const MODE_TXT: Record<Mode, string> = {
  manual: "Nada roda sozinho. Você importa, edita, aprova e agenda.",
  semi: "O piloto prepara tudo; as publicações esperam sua aprovação.",
  auto: "O piloto processa, agenda e publica conforme as etapas ligadas abaixo.",
};

function ProfileAuto({ p, onSaved }: { p: Profile; onSaved: () => void }) {
  const toast = useToast();
  const [mode, setMode] = useState<Mode>(p.mode);
  const [flags, setFlags] = useState<Record<string, boolean>>(p.pipeline || {});
  useEffect(() => { setMode(p.mode); setFlags(p.pipeline || {}); }, [p.id, p.mode, p.pipeline]);
  const dirty = mode !== p.mode || JSON.stringify(flags) !== JSON.stringify(p.pipeline || {});
  const save = async () => {
    try { await api.put(`/api/profiles/${p.id}`, { ...p, mode, pipeline: flags }); toast(`Automação de ${p.name} salva`); onSaved(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <Panel title={p.name} icon={<Bot size={15} />} right={<span className="text-[12px] text-muted">{p.posts_per_day} post(s)/dia por rede</span>}>
      <div className="space-y-3">
        <Seg value={mode} onChange={setMode} options={[{ v: "manual", l: "Manual" }, { v: "semi", l: "Semiautomático" }, { v: "auto", l: "Autônomo" }]} />
        <p className="text-[12px] text-ink2">{MODE_TXT[mode]}</p>
        <div className={`grid gap-x-4 sm:grid-cols-2 ${mode === "manual" ? "pointer-events-none opacity-40" : ""}`}>
          {STAGES.map(([k, l, h]) => (
            <Toggle key={k} checked={!!flags[k]} onChange={(v) => setFlags({ ...flags, [k]: v })}
              label={<span>{l} <span className="text-[11px] text-muted">· {h}</span></span>} />
          ))}
        </div>
        <div className="flex justify-end"><button className="btn btn-primary" disabled={!dirty} onClick={save}>Salvar</button></div>
      </div>
    </Panel>
  );
}

export default function Automations() {
  const { profiles, reloadProfiles, reloadOverview } = useApp();
  const toast = useToast();
  const [st, reloadSt] = usePoll(() => api.get<any>("/api/system/status"), 4000);
  const [s] = usePoll(() => api.get<any>("/api/system/settings"), 0);
  const [jobs, reloadJobs] = usePoll(() => api.get<any[]>("/api/jobs?limit=60"), 3000);
  const active = (jobs || []).filter((j) => ["queued", "running"].includes(j.status));
  const recent = (jobs || []).filter((j) => !["queued", "running"].includes(j.status)).slice(0, 25);
  const runNow = async () => { await api.post("/api/system/autopilot/run"); toast("Piloto automático executado agora", "info"); reloadJobs(); reloadOverview(); };
  const pause = async () => { await api.post("/api/jobs/pause", { paused: !st?.paused }); reloadSt(); };
  const kill = async () => {
    const on = !st?.kill_switch;
    if (on && !confirm("Interromper TODAS as automações?")) return;
    await api.post("/api/system/kill-switch", { active: on }); reloadSt(); reloadOverview();
  };
  const kindL: Record<string, string> = { analyze: "Análise", render: "Renderização", content: "Textos", publish: "Publicação" };

  return (
    <div className="space-y-5">
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Piloto automático" icon={<RefreshCw size={15} />}>
          <p className="text-[13px] text-ink2">Roda a cada <b className="text-ink">{s?.autopilot_interval_min || 10} min</b> para os perfis em modo Semiautomático ou Autônomo. O intervalo é definido em Configurações.</p>
          <button className="btn mt-3 w-full" disabled={!!st?.kill_switch} onClick={runNow}><Play size={14} />Rodar agora</button>
        </Panel>
        <Panel title="Fila de processamento" icon={<ListChecks size={15} />}>
          <p className="text-[13px] text-ink2"><b className="font-mono text-ink">{active.length}</b> tarefa(s) ativa(s) · {st?.workers ?? "?"} renderizações em paralelo · {st?.speed_per_min ?? 0} vídeos/min</p>
          <button className="btn mt-3 w-full" onClick={pause}>{st?.paused ? <><Play size={14} />Retomar fila</> : <><Pause size={14} />Pausar fila</>}</button>
        </Panel>
        <Panel title="Parada de emergência" icon={<Power size={15} />}>
          <p className="text-[13px] text-ink2">Interrompe publicação, piloto automático e renderização de uma vez. Nada é apagado.</p>
          <button className={`btn mt-3 w-full ${st?.kill_switch ? "btn-primary" : "btn-danger"}`} onClick={kill}><Power size={14} />{st?.kill_switch ? "Retomar automações" : "Parar tudo"}</button>
        </Panel>
      </div>

      <div>
        <h2 className="mb-2 text-[13px] font-semibold text-ink">Automação por perfil</h2>
        {profiles.length === 0 ? <Empty title="Nenhum perfil" /> : (
          <div className="grid gap-4 xl:grid-cols-2">{profiles.map((p) => <ProfileAuto key={p.id} p={p} onSaved={reloadProfiles} />)}</div>
        )}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title={`Em execução (${active.length})`} icon={<Play size={15} />} bodyClass="p-2">
          {active.length === 0 ? <div className="py-8 text-center text-[13px] text-muted">Nenhuma tarefa rodando.</div> : (
            <ul className="space-y-1">{active.map((j) => (
              <li key={j.id} className="rounded-ctl rounded-ctl border border-line px-3 py-2 text-[12px]">
                <div className="flex items-center gap-2"><span className="font-medium text-ink">{kindL[j.kind] || j.kind} #{j.ref_id}</span><Status s={j.status} />
                  <span className="flex-1 truncate text-muted">{j.message}</span>
                  <button className="btn !min-h-0 !px-2 !py-0.5 !text-[11px]" onClick={async () => { await api.post(`/api/jobs/${j.id}/cancel`); reloadJobs(); }}>Cancelar</button></div>
                {j.status === "running" && <Progress value={j.progress} className="mt-2" />}
              </li>))}</ul>
          )}
        </Panel>
        <Panel title="Concluídas recentemente" icon={<ListChecks size={15} />} bodyClass="p-2">
          <ul className="max-h-80 space-y-1 overflow-y-auto">{recent.map((j) => (
            <li key={j.id} className="flex items-center gap-2 rounded-ctl px-2 py-1.5 text-[12px] hover:bg-panel2">
              <span className="w-28 shrink-0 text-ink2">{kindL[j.kind] || j.kind} #{j.ref_id}</span><Status s={j.status} />
              <span className="flex-1 truncate text-muted" title={j.message}>{j.message}</span>
            </li>))}</ul>
        </Panel>
      </div>
    </div>
  );
}
