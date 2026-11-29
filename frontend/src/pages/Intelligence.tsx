import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApp } from "../App";
import { api, fmtNum, PLATFORM_LABEL } from "../services/api";
import { Empty, Panel, Seg, usePoll, useToast } from "../components/ui";

const tip = { contentStyle: { background: "#0c100e", border: "1px solid #1d2622", fontSize: 12 }, itemStyle: { color: "#e6ede8" } };

function Bars({ data, title }: { data: any[]; title: string }) {
  return (
    <Panel title={title}>
      {data.length === 0 ? <div className="py-8 text-center text-[12px] text-muted">Sem dados ainda</div> : (
        <div className="h-52">
          <ResponsiveContainer>
            <BarChart data={data} margin={{ left: -18, right: 6, top: 6 }}>
              <CartesianGrid stroke="#1d2622" vertical={false} />
              <XAxis dataKey="label" tick={{ fill: "#76857b", fontSize: 11 }} />
              <YAxis tick={{ fill: "#76857b", fontSize: 11 }} />
              <Tooltip {...tip} formatter={(v: number, _n, p: any) => [`${fmtNum(v)} views (mediana) · n=${p.payload.n}${p.payload.reliable ? "" : " · amostra pequena"}`, ""]} />
              <Bar dataKey="median_views">
                {data.map((d, i) => <Cell key={i} fill={d.reliable ? "#39FF14" : "#1f5a14"} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      <div className="mt-1 text-[10px] text-muted">Verde forte = grupo com amostra suficiente (≥3 publicações)</div>
    </Panel>
  );
}

export default function Intelligence() {
  const { current } = useApp();
  const toast = useToast();
  const [platform, setPlatform] = useState("");
  const [data, reload] = usePoll(() => api.get<any>(`/api/system/intelligence?${current ? `profile_id=${current.id}` : ""}${platform ? `&platform=${platform}` : ""}`), 0, [current?.id, platform]);
  if (!current) return <Empty title="Crie um perfil primeiro" />;
  const refresh = async () => { const r = await api.post<{ updated: number }>("/api/metrics/refresh"); toast(`Métricas atualizadas: ${r.updated} publicações`); reload(); };
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-2">
          <Seg value={platform} onChange={setPlatform} options={[{ v: "", l: "Todas" }, ...["instagram", "facebook", "youtube", "tiktok"].map((p) => ({ v: p, l: PLATFORM_LABEL[p] }))]} />
          <button className="btn" onClick={refresh}>Coletar métricas agora</button>
        </div>
      </div>
      <div className={`hud px-5 py-4 ${data?.confident ? "" : "border-warn/40"}`}>
        <div className="flex flex-wrap items-center gap-4">
          <div className="relative h-16 w-16 shrink-0"><div className="orb absolute inset-0 rounded-full bg-[radial-gradient(circle,#22e4ff_0%,#0b3d52_55%,transparent_70%)]" /></div>
          <div className="min-w-0 flex-1">
            <div className="font-semibold text-xs text-cyan-hud">{data?.confident ? "Modo otimização" : "Modo exploração"}</div>
            <div className="text-[13px] text-neon-soft">{data?.message}</div>
          </div>
          <div className="grid grid-cols-3 gap-4 text-center">
            <div><div className="lbl">Melhores horas</div><div className="font-mono font-semibold text-neon">{data?.best_hours?.length ? data.best_hours.map((h: number) => `${h}h`).join(" · ") : "—"}</div></div>
            <div><div className="lbl">Melhores dias</div><div className="font-mono font-semibold text-neon">{data?.best_weekdays?.join(" · ") || "—"}</div></div>
            <div><div className="lbl">Melhor duração</div><div className="font-mono font-semibold text-neon">{data?.best_duration || "—"}</div></div>
          </div>
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Bars title="Desempenho por horário" data={data?.by_hour || []} />
        <Bars title="Desempenho por dia da semana" data={data?.by_weekday || []} />
        <Bars title="Desempenho por duração" data={data?.by_duration || []} />
        <Bars title="Desempenho por plataforma" data={(data?.by_platform || []).map((x: any) => ({ ...x, label: PLATFORM_LABEL[x.key] || x.key }))} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Próximos horários sugeridos">
          <div className="space-y-1.5">
            {(data?.next_slots || []).map((s: any, i: number) => (
              <div key={i} className="flex items-center justify-between rounded-ctl border border-line px-3 py-1.5 text-[13px]">
                <span className="text-neon-soft">{new Date(s.at).toLocaleString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>
                <span className={`text-[11px] ${s.basis === "dados" ? "text-neon" : s.basis === "teste" ? "text-cyan-hud" : "text-warn"}`}>{s.basis === "dados" ? "baseado em dados" : s.basis === "teste" ? "teste de horário" : "hipótese inicial"}</span>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="Melhores publicações">
          {(data?.top_posts || []).length === 0 ? <div className="py-6 text-center text-[12px] text-muted">Publique e colete métricas para ver o ranking.</div> :
            <div className="space-y-1.5">{data.top_posts.map((p: any) => (
              <a key={p.post_id} href={p.url || undefined} target="_blank" rel="noreferrer" className="flex items-center gap-3 rounded-ctl border border-line px-3 py-1.5 text-[12px] hover:border-neon/50">
                <span className="font-mono font-semibold text-neon">{fmtNum(p.views)}</span><span className="text-muted">{PLATFORM_LABEL[p.platform]}</span>
                <span className="truncate text-neon-soft">{p.headline || `corte #${p.clip_id}`}</span><span className="ml-auto text-cyan-hud">{p.eng}% eng.</span>
              </a>))}</div>}
        </Panel>
      </div>
    </div>
  );
}

