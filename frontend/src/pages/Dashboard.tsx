import { useState } from "react";
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, CalendarClock, CheckCircle2, Film, Info, Link2, Send, Users, XCircle, Zap } from "lucide-react";
import { useApp } from "../App";
import { api, fmtDate, fmtNum, PLATFORM_COLOR, PLATFORM_LABEL } from "../services/api";
import { chartTheme, Empty, JarvisConsole, Kpi, Panel, Seg, Skeleton, Status, usePoll } from "../components/ui";

export default function Dashboard() {
  const { current, profiles, go, setCurrent, overview } = useApp();
  const [scope, setScope] = useState<"perfil" | "todos">("perfil");
  const [days, setDays] = useState("30");
  const pid = scope === "perfil" && current ? current.id : null;
  const [d] = usePoll(() => api.get<any>(`/api/system/dashboard?days=${days}${pid ? `&profile_id=${pid}` : ""}`), 15000, [pid, days]);
  const t = d?.totals || {};
  const series = (d?.series || []).map((x: any) => ({ ...x, label: x.date.slice(5).split("-").reverse().join("/") }));
  const s = overview?.stages || {};
  const hasActivity = series.some((x: any) => x.published || x.views || x.rendered);

  if (profiles.length === 0) {
    return (
      <div className="mx-auto mt-10 max-w-xl text-center">
        <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-neon/40 bg-neon/10 text-neon"><Users size={26} /></div>
        <h2 className="text-xl font-semibold text-ink">Bem-vindo ao Dark Media Engine</h2>
        <p className="mt-2 text-ink2">Crie o primeiro perfil. Depois importe vídeos, escolha um template e processe em massa.</p>
        <button className="btn btn-primary mt-6" onClick={() => go("perfis")}>＋ Criar primeiro perfil</button>
      </div>
    );
  }

  const icons = { error: <XCircle size={15} className="text-danger" />, warn: <AlertTriangle size={15} className="text-warn" />, info: <Info size={15} className="text-cyan-hud" /> };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <Seg value={scope} onChange={setScope} options={[{ v: "perfil", l: current ? current.name : "Perfil atual" }, { v: "todos", l: "Todos os perfis" }]} />
        <Seg value={days} onChange={setDays} options={[{ v: "7", l: "7 dias" }, { v: "30", l: "30 dias" }, { v: "90", l: "90 dias" }]} />
      </div>

      {/* 1 · números principais */}
      {!d ? <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[92px]" />)}</div> : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Kpi label="Perfis ativos" value={profiles.filter((p) => p.active).length} icon={<Users size={14} />} onClick={() => go("perfis")} />
          <Kpi label="Vídeos importados" value={fmtNum(t.videos || 0)} icon={<Film size={14} />} sub={pid && s.new ? `${s.new} novo(s) para analisar` : undefined} onClick={() => go("biblioteca")} />
          <Kpi label="Vídeos prontos" value={fmtNum(t.clips_rendered || 0)} icon={<CheckCircle2 size={14} />} sub={pid && s.suggested ? `${s.suggested} corte(s) na espera` : undefined} onClick={() => go("editor")} />
          <Kpi label="Agendados" value={t.scheduled || 0} accent="text-cyan-hud" icon={<CalendarClock size={14} />} sub={t.awaiting_approval ? `${t.awaiting_approval} aguardando aprovação` : undefined} onClick={() => go("calendario")} />
          <Kpi label="Publicados" value={fmtNum(t.published || 0)} accent="text-neon" icon={<Send size={14} />} sub={t.assisted ? `+${t.assisted} exportados (assistido)` : undefined} onClick={() => go("calendario")} />
          <Kpi label="Falhas" value={t.failed || 0} accent={t.failed ? "text-danger" : "text-ink"} icon={<XCircle size={14} />} sub={t.failed ? "abrir calendário para tentar de novo" : "nenhuma falha"} onClick={() => go("calendario")} />
        </div>
      )}

      {/* 2 · o que fazer agora + desempenho */}
      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Precisa da sua atenção" icon={<AlertTriangle size={15} />} bodyClass="p-2">
          {!overview ? <div className="space-y-2 p-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-9" />)}</div> :
            overview.attention.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center"><CheckCircle2 className="text-neon" /><div className="text-[13px] text-ink">Tudo em dia</div><div className="text-[12px] text-muted">Nenhuma pendência no perfil {current?.name}.</div></div>
            ) : (
              <ul className="space-y-1">
                {overview.attention.map((a, i) => (
                  <li key={i}>
                    <button onClick={() => go(a.page)} className="flex w-full items-start gap-2.5 rounded-ctl px-2.5 py-2 text-left text-[13px] text-ink transition hover:bg-panel2">
                      <span className="mt-0.5">{icons[a.level]}</span><span className="flex-1">{a.text}</span><span className="text-[12px] text-muted">abrir →</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
        </Panel>
        <Panel title="Desempenho" icon={<Zap size={15} />} className="xl:col-span-2" right={
          <div className="flex gap-4 text-[12px] text-ink2">
            <span>Views <b className="font-mono text-ink">{fmtNum(t.views || 0)}</b></span>
            <span>Seguidores <b className="font-mono text-ink">{fmtNum(t.followers || 0)}</b></span>
            <span>Engajamento <b className="font-mono text-ink">{t.engagement_rate != null ? `${t.engagement_rate}%` : "—"}</b></span>
          </div>}>
          {!d ? <Skeleton className="h-56" /> : !hasActivity ? (
            <Empty title="Sem atividade no período">Publicações, renderizações e views aparecem aqui assim que acontecerem. Nenhum número é simulado.</Empty>
          ) : (
            <div className="h-56">
              <ResponsiveContainer>
                <AreaChart data={series} margin={{ left: -12, right: 4, top: 6 }}>
                  <defs><linearGradient id="gv" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#39FF14" stopOpacity={0.3} /><stop offset="100%" stopColor="#39FF14" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid stroke={chartTheme.grid} vertical={false} />
                  <XAxis dataKey="label" tick={chartTheme.axis} interval="preserveStartEnd" tickLine={false} axisLine={false} />
                  <YAxis yAxisId="v" tick={chartTheme.axis} tickFormatter={fmtNum} tickLine={false} axisLine={false} />
                  <YAxis yAxisId="c" orientation="right" tick={chartTheme.axis} allowDecimals={false} tickLine={false} axisLine={false} />
                  <Tooltip {...chartTheme.tooltip} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Area yAxisId="v" type="monotone" dataKey="views" name="Views" stroke="#39FF14" fill="url(#gv)" strokeWidth={2} />
                  <Area yAxisId="c" type="linear" dataKey="published" name="Publicados" stroke="#2dd4ef" fill="transparent" strokeWidth={1.6} />
                  <Area yAxisId="c" type="linear" dataKey="rendered" name="Renderizados" stroke="#f5b83d" fill="transparent" strokeWidth={1.2} strokeDasharray="4 3" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>
      </div>

      {/* 3 · operação */}
      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="Próximas publicações" icon={<CalendarClock size={15} />} bodyClass="p-2" right={<button className="btn !min-h-0 !py-1" onClick={() => go("calendario")}>Calendário</button>}>
          {!overview ? <Skeleton className="h-40" /> : overview.upcoming.length === 0 ? <div className="py-10 text-center text-[13px] text-muted">Nada agendado.</div> : (
            <ul className="space-y-1">
              {overview.upcoming.map((p) => (
                <li key={p.id} className="flex items-center gap-2.5 rounded-ctl px-2 py-1.5 hover:bg-panel2">
                  {p.clip_thumb ? <img src={p.clip_thumb} alt="" className="h-10 w-6 rounded object-cover" /> : <div className="h-10 w-6 rounded bg-black" />}
                  <div className="min-w-0 flex-1 text-[12px]">
                    <div className="flex items-center gap-2"><span className="font-medium" style={{ color: PLATFORM_COLOR[p.platform] }}>{PLATFORM_LABEL[p.platform]}</span><span className="font-mono text-ink2">{fmtDate(p.scheduled_at)}</span></div>
                    <div className="truncate text-muted">{p.clip_headline || `corte #${p.clip_id}`}</div>
                  </div>
                  <Status s={p.status} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Perfis" icon={<Users size={15} />} bodyClass="p-2">
          <ul className="space-y-1">
            {profiles.map((p) => {
              const m = d?.by_profile?.find((x: any) => x.profile_id === p.id);
              return (
                <li key={p.id}>
                  <button onClick={() => { setCurrent(p.id); go("biblioteca"); }} className={`flex w-full items-center gap-3 rounded-ctl px-2 py-2 text-left transition hover:bg-panel2 ${current?.id === p.id ? "bg-neon/5" : ""}`}>
                    <div className="h-8 w-8 shrink-0 overflow-hidden rounded-full border border-line2">{p.logo_url ? <img src={p.logo_url} alt="" className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center text-[13px] font-semibold text-neon">{p.name[0]}</div>}</div>
                    <div className="min-w-0 flex-1"><div className="truncate text-[13px] font-medium text-ink">{p.name}</div>
                      <div className="text-[11px] text-muted">{p.stats.clips ?? 0} prontos · {p.stats.scheduled ?? 0} agendados · {p.stats.published ?? 0} publicados</div></div>
                    <div className="text-right"><div className="font-mono text-[13px] text-ink">{fmtNum(m?.views || 0)}</div><div className="text-[10px] text-muted">views</div></div>
                  </button>
                </li>);
            })}
          </ul>
        </Panel>
        <Panel title="Integrações" icon={<Link2 size={15} />} bodyClass="p-2" right={<button className="btn !min-h-0 !py-1" onClick={() => go("redes")}>Gerenciar</button>}>
          {!overview ? <Skeleton className="h-32" /> : overview.accounts.length === 0 ? (
            <div className="py-8 text-center text-[13px] text-muted">Nenhuma conta vinculada a este perfil.<div className="mt-2"><button className="btn" onClick={() => go("redes")}>Conectar redes</button></div></div>
          ) : (
            <ul className="space-y-1">
              {overview.accounts.map((a) => (
                <li key={a.id} className="flex items-center gap-2 rounded-ctl px-2 py-2 text-[13px]">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: PLATFORM_COLOR[a.platform] }} />
                  <span className="font-medium" style={{ color: PLATFORM_COLOR[a.platform] }}>{PLATFORM_LABEL[a.platform]}</span>
                  <span className="min-w-0 flex-1 truncate text-ink2">{a.name}</span>
                  <span className="text-[11px] text-muted">{a.mode === "api" ? "API" : "assistido"}</span>
                  <Status s={a.mode === "assisted" ? "assisted_acc" : a.status} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <JarvisConsole height="h-44" />
    </div>
  );
}
