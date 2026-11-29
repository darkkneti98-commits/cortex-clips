import { useState } from "react";
import { useApp } from "../App";
import { api, Profile, NICHES, PLATFORM_LABEL, PLATFORM_COLOR } from "../services/api";
import { Empty, Field, Modal, Panel, Seg, Toggle, useToast } from "../components/ui";

const BLANK: Partial<Profile> = {
  name: "", username: "", niche: NICHES[0], category: "", color_primary: "#39FF14", color_bg: "#FFFFFF",
  posts_per_day: 3, preferred_hours: [12, 18, 21], networks: ["instagram", "tiktok", "youtube"], strategy: "",
  language: "pt-BR", mode: "semi", pipeline: { analyze: true, cut: true, render: true, content: true, schedule: true, publish: false },
  clip_durations: [30, 60], active: true,
};
const STAGES: [string, string][] = [["analyze", "Analisar vídeos"], ["cut", "Cortar melhores trechos"], ["render", "Renderizar 9:16"],
  ["content", "Gerar textos com IA"], ["schedule", "Agendar nos melhores horários"], ["publish", "Publicar sem aprovação"]];
const MODES = { manual: "Você importa, edita e publica.", semi: "A IA prepara tudo; você aprova antes de publicar.", auto: "A IA processa, agenda e publica conforme as permissões." };

export default function Profiles() {
  const { profiles, reloadProfiles, setCurrent, current, go } = useApp();
  const toast = useToast();
  const [edit, setEdit] = useState<Partial<Profile> | null>(null);
  const [logo, setLogo] = useState<File | null>(null);

  const save = async () => {
    if (!edit?.name?.trim()) return toast("Dê um nome ao perfil", "err");
    try {
      const body = { ...BLANK, ...edit };
      const p = edit.id ? await api.put<Profile>(`/api/profiles/${edit.id}`, body) : await api.post<Profile>("/api/profiles", body);
      if (logo) { const f = new FormData(); f.append("file", logo); await api.form(`/api/profiles/${p.id}/logo`, f); }
      toast(edit.id ? "Perfil atualizado" : "Perfil criado");
      setEdit(null); setLogo(null); reloadProfiles(); setCurrent(p.id);
    } catch (e: any) { toast(e.message, "err"); }
  };
  const remove = async (p: Profile) => {
    if (!confirm(`Excluir o perfil "${p.name}" com TODOS os vídeos, cortes e agendamentos?`)) return;
    await api.del(`/api/profiles/${p.id}`); toast("Perfil excluído"); reloadProfiles();
  };
  const set = (k: keyof Profile, v: any) => setEdit((e) => ({ ...e!, [k]: v }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-ink2">{profiles.length} perfil(is). O perfil selecionado no topo é usado em todas as telas.</p>
        <button className="btn btn-primary" onClick={() => setEdit({ ...BLANK })}>＋ Novo perfil</button>
      </div>

      {profiles.length === 0 ? (
        <Empty title="Nenhum perfil criado">Crie seu primeiro perfil dark. Você poderá preencher @usuário e redes depois.</Empty>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {profiles.map((p) => (
            <Panel key={p.id} className={current?.id === p.id ? "shadow-neon" : ""}>
              <div className="flex gap-3">
                <div className="h-14 w-14 shrink-0 overflow-hidden rounded-full border border-neon/50 bg-panel2">
                  {p.logo_url ? <img src={p.logo_url} alt="" className="h-full w-full object-cover" /> :
                    <div className="flex h-full items-center justify-center font-mono font-semibold text-lg text-neon">{p.name[0]}</div>}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[15px] font-semibold text-ink">{p.name}</div>
                  <div className="text-[12px] text-muted">{p.username ? `@${p.username}` : "sem @ ainda"} · {p.niche || "sem nicho"}</div>
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {p.networks.map((n) => <span key={n} className="border px-1.5 text-[10px]" style={{ color: PLATFORM_COLOR[n], borderColor: PLATFORM_COLOR[n] + "66" }}>{PLATFORM_LABEL[n]}</span>)}
                  </div>
                </div>
                <span className={`h-fit rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${p.mode === "auto" ? "text-neon ring-neon/40" : p.mode === "semi" ? "text-warn ring-warn/40" : "text-muted ring-line2"}`}>{{ auto: "Autônomo", semi: "Semiautomático", manual: "Manual" }[p.mode]}</span>
              </div>
              <div className="mt-3 grid grid-cols-4 gap-2 border-t border-line pt-3 text-center">
                {[["Vídeos", p.stats.videos], ["Prontos", p.stats.clips], ["Agenda", p.stats.scheduled], ["Publicados", p.stats.published]].map(([l, v]) => (
                  <div key={l as string}><div className="font-mono text-base font-semibold text-ink">{v ?? 0}</div><div className="text-[11px] text-muted">{l}</div></div>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button className="btn" onClick={() => { setCurrent(p.id); go("biblioteca"); }}>Abrir</button>
                <button className="btn" onClick={() => setEdit({ ...p })}>Editar</button>
                <button className="btn btn-danger ml-auto" onClick={() => remove(p)}>Excluir</button>
              </div>
            </Panel>
          ))}
        </div>
      )}

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar perfil" : "Novo perfil"} wide>
        {edit && (
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Nome do projeto"><input className="inp" value={edit.name} onChange={(e) => set("name", e.target.value)} placeholder="Dino Nostálgico" /></Field>
                <Field label="@ usuário"><input className="inp" value={edit.username} onChange={(e) => set("username", e.target.value.replace("@", ""))} placeholder="(preencha depois)" /></Field>
                <Field label="Nicho">
                  <select className="inp" value={edit.niche} onChange={(e) => set("niche", e.target.value)}>
                    {[...new Set([...NICHES, edit.niche || ""])].filter(Boolean).map((n) => <option key={n}>{n}</option>)}
                  </select>
                </Field>
                <Field label="Categoria"><input className="inp" value={edit.category} onChange={(e) => set("category", e.target.value)} placeholder="ex: nostalgia anos 90" /></Field>
              </div>
              <Field label="Redes sociais do perfil">
                <div className="flex flex-wrap gap-1.5">
                  {Object.keys(PLATFORM_LABEL).map((n) => {
                    const on = edit.networks?.includes(n);
                    return <button key={n} type="button" onClick={() => set("networks", on ? edit.networks!.filter((x) => x !== n) : [...(edit.networks || []), n])}
                      className="border px-2 py-1 text-[11px] uppercase tracking-wider transition" style={{ color: on ? PLATFORM_COLOR[n] : "#76857b", borderColor: on ? PLATFORM_COLOR[n] : "#1d2622", background: on ? PLATFORM_COLOR[n] + "18" : "transparent" }}>{PLATFORM_LABEL[n]}</button>;
                  })}
                </div>
              </Field>
              <div className="grid grid-cols-3 gap-3">
                <Field label="Cor de destaque"><input type="color" className="inp h-9 !p-1" value={edit.color_primary} onChange={(e) => set("color_primary", e.target.value)} /></Field>
                <Field label="Fundo do template"><input type="color" className="inp h-9 !p-1" value={edit.color_bg} onChange={(e) => set("color_bg", e.target.value)} /></Field>
                <Field label="Logotipo"><input type="file" accept="image/*" className="inp !py-1 text-[11px]" onChange={(e) => setLogo(e.target.files?.[0] || null)} /></Field>
              </div>
              <Field label="Estratégia de crescimento" hint="A IA usa este texto para escrever legendas e escolher cortes.">
                <textarea className="inp h-20" value={edit.strategy} onChange={(e) => set("strategy", e.target.value)} placeholder="Ex.: cenas nostálgicas de desenhos dos anos 90 com pergunta para gerar comentários." />
              </Field>
            </div>
            <div className="space-y-3">
              <Field label="Modo de funcionamento">
                <Seg value={edit.mode!} onChange={(v) => set("mode", v)} options={[{ v: "manual", l: "Manual" }, { v: "semi", l: "Semiautomático" }, { v: "auto", l: "Autônomo" }]} />
                <p className="mt-1.5 text-[12px] text-muted">{MODES[edit.mode!]}</p>
              </Field>
              <div className="rounded-ctl border border-line p-3">
                <span className="lbl">Etapas automáticas</span>
                {STAGES.map(([k, l]) => <Toggle key={k} label={l} checked={!!edit.pipeline?.[k]} onChange={(v) => set("pipeline", { ...edit.pipeline, [k]: v })} />)}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Publicações por dia (por rede)"><input type="number" min={1} max={50} className="inp" value={edit.posts_per_day} onChange={(e) => set("posts_per_day", Number(e.target.value))} /></Field>
                <Field label="Idioma"><select className="inp" value={edit.language} onChange={(e) => set("language", e.target.value)}><option>pt-BR</option><option>en-US</option><option>es-ES</option></select></Field>
              </div>
              <Field label="Horários preferenciais (hipótese inicial)" hint="Usados até existirem dados reais suficientes.">
                <div className="flex flex-wrap gap-1">
                  {Array.from({ length: 24 }, (_, h) => h).map((h) => {
                    const on = edit.preferred_hours?.includes(h);
                    return <button key={h} type="button" onClick={() => set("preferred_hours", on ? edit.preferred_hours!.filter((x) => x !== h) : [...(edit.preferred_hours || []), h].sort((a, b) => a - b))}
                      className={`w-9 border py-0.5 text-[11px] ${on ? "border-neon bg-neon/15 text-neon" : "border-line text-muted"}`}>{String(h).padStart(2, "0")}</button>;
                  })}
                </div>
              </Field>
              <Field label="Durações dos cortes (segundos)">
                <div className="flex flex-wrap gap-1.5">
                  {[15, 30, 45, 60, 90].map((d) => {
                    const on = edit.clip_durations?.includes(d);
                    return <button key={d} type="button" onClick={() => set("clip_durations", on ? edit.clip_durations!.filter((x) => x !== d) : [...(edit.clip_durations || []), d].sort((a, b) => a - b))}
                      className={`border px-3 py-1 text-[12px] ${on ? "border-neon bg-neon/15 text-neon" : "border-line text-muted"}`}>{d}s</button>;
                  })}
                  <input type="number" min={5} max={180} placeholder="outro" className="inp !w-20 !py-1" onKeyDown={(e) => {
                    const v = Number((e.target as HTMLInputElement).value);
                    if (e.key === "Enter" && v >= 5) { set("clip_durations", [...new Set([...(edit.clip_durations || []), v])].sort((a, b) => a - b)); (e.target as HTMLInputElement).value = ""; }
                  }} />
                </div>
              </Field>
              <div className="flex justify-end gap-2 pt-2">
                <button className="btn" onClick={() => setEdit(null)}>Cancelar</button>
                <button className="btn btn-primary" onClick={save}>Salvar perfil</button>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
