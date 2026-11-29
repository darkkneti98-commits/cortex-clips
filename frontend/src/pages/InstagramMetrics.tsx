import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend } from "recharts";
import { useApp } from "../App";
import { api, fmtDate, fmtNum } from "../services/api";
import { Empty, Kpi, Panel, Seg, Status, usePoll, useToast } from "../components/ui";

const IG = "#ff4fa3";
const tip = { contentStyle: { background: "#0c100e", border: "1px solid #1d2622", fontSize: 12 }, labelStyle: { color: "#76857b" } };

export default function InstagramMetrics() {
  const { go } = useApp();
  const toast = useToast();
  const [accounts] = usePoll(() => api.get<any[]>("/api/instagram/accounts"), 0);
  const [aid, setAid] = useState<number | null>(null);
  const [days, setDays] = useState("7");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!aid && accounts?.length) setAid(accounts[0].id); }, [accounts, aid]);
  const [d, reload, loading] = usePoll(() => aid ? api.get<any>(`/api/instagram/${aid}/overview?days=${days}`) : Promise.resolve(null), 60000, [aid, days]);

  if (accounts && accounts.length === 0) {
    return <Empty title="Nenhum Instagram conectado">Conecte uma conta em Integrações para ver as métricas aqui.
      <div className="mt-3"><button className="btn" onClick={() => go("integracoes")}>Ir para Integrações</button></div></Empty>;
  }
  const refresh = async () => {
    setBusy(true);
    try { const r = await api.post<{ updated: number }>("/api/metrics/refresh"); toast(`Métricas atualizadas: ${r.updated} publicação(ões)`); reload(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const p = d?.profile, ins = d?.insights, t = d?.totals || {};
  const pub = (d?.posts || []).filter((x: any) => x.status === "published");
  const chart = pub.filter((x: any) => x.metrics).slice(0, 20).reverse().map((x: any) => ({
    label: `#${x.clip_id}`, Views: x.metrics.views, Alcance: x.metrics.reach,
    Interações: x.metrics.likes + x.metrics.comments + x.metrics.shares + x.metrics.saves,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <div className="h-12 w-12 shrink-0 overflow-hidden rounded-full border-2" style={{ borderColor: IG }}>
          {p?.profile_picture_url ? <img src={p.profile_picture_url} alt="" className="h-full w-full object-cover" /> :
            <div className="flex h-full items-center justify-center font-hud" style={{ color: IG }}>IG</div>}
        </div>
        <div>
          <h2 className="text-[16px] font-semibold text-ink">Métricas do Instagram</h2>
          <div className="text-[13px] text-muted">{p ? <>@{p.username} · {p.name}</> : d?.account?.name || "carregando…"}</div>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {accounts && accounts.length > 1 && (
            <select className="inp !w-auto" value={aid ?? ""} onChange={(e) => setAid(Number(e.target.value))}>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>)}
          <Seg value={days} onChange={setDays} options={[{ v: "1", l: "24h" }, { v: "7", l: "7 dias" }, { v: "28", l: "28 dias" }]} />
          <button className="btn" disabled={busy} onClick={refresh}>{busy ? "Atualizando…" : "↻ Atualizar métricas"}</button>
        </div>
      </div>

      {(d?.errors || []).length > 0 && (
        <div className="border border-warn/40 bg-warn/10 px-4 py-2 text-[12px] text-warn">
          {d.errors.map((e: string, i: number) => <div key={i}>⚠ {e}</div>)}
          <div className="mt-1 text-muted">Se o erro fala de token ou sessão, reconecte o Instagram em Integrações.</div>
        </div>
      )}

      <div>
        <div className="lbl">Conta</div>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Kpi label="Seguidores" value={p ? fmtNum(p.followers_count ?? 0) : "—"} accent="text-[#ff4fa3]" sub={p ? `seguindo ${fmtNum(p.follows_count ?? 0)}` : undefined} />
          <Kpi label="Publicações no perfil" value={p ? fmtNum(p.media_count ?? 0) : "—"} sub={`${t.published ?? 0} feitas pelo app`} />
          <Kpi label={`Alcance (${days === "1" ? "24h" : days + " dias"})`} value={ins?.reach != null ? fmtNum(ins.reach) : "—"} sub="contas únicas que viram" />
          <Kpi label={`Visualizações (${days === "1" ? "24h" : days + " dias"})`} value={ins?.views != null ? fmtNum(ins.views) : "—"} />
          <Kpi label="Contas que interagiram" value={ins?.accounts_engaged != null ? fmtNum(ins.accounts_engaged) : "—"} />
          <Kpi label="Interações no período" value={ins?.total_interactions != null ? fmtNum(ins.total_interactions) : "—"} sub={ins ? `${fmtNum(ins.likes ?? 0)} curtidas · ${fmtNum(ins.comments ?? 0)} coment.` : undefined} />
          <Kpi label="Novos seguidores" value={ins?.follows != null ? `+${fmtNum(ins.follows)}` : ins?.net_follows != null ? fmtNum(ins.net_follows) : "—"} sub={ins?.unfollows != null ? `${fmtNum(ins.unfollows)} deixaram de seguir` : "a Meta só informa com 100+ seguidores"} />
          <Kpi label="Na fila do app" value={t.scheduled ?? 0} accent="text-cyan-hud" sub="Reels agendados" />
        </div>
      </div>

      <div>
        <div className="lbl">Reels publicados pelo app</div>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          <Kpi label="Views" value={fmtNum(t.views ?? 0)} />
          <Kpi label="Alcance" value={fmtNum(t.reach ?? 0)} />
          <Kpi label="Curtidas" value={fmtNum(t.likes ?? 0)} />
          <Kpi label="Comentários" value={fmtNum(t.comments ?? 0)} />
          <Kpi label="Compartilhamentos" value={fmtNum(t.shares ?? 0)} />
          <Kpi label="Engajamento" value={t.engagement != null ? `${t.engagement}%` : "—"} sub={`${t.measured ?? 0} de ${t.published ?? 0} medidos`} />
        </div>
      </div>

      <Panel title="Desempenho por Reel">
        {chart.length === 0 ? (
          <div className="py-10 text-center text-[12px] text-muted">
            {loading ? "Carregando…" : "Ainda não há métricas dos Reels. O app coleta a cada 3 horas, ou clique em “Atualizar métricas”. Reels muito recentes podem levar alguns minutos para ter números."}
          </div>
        ) : (
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={chart} margin={{ left: -10, right: 8, top: 8 }}>
                <CartesianGrid stroke="#1d2622" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: "#76857b", fontSize: 11 }} />
                <YAxis tick={{ fill: "#76857b", fontSize: 11 }} tickFormatter={fmtNum} />
                <Tooltip {...tip} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="Views" fill={IG} />
                <Bar dataKey="Alcance" fill="#22e4ff" />
                <Bar dataKey="Interações" fill="#39FF14" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Panel>

      <Panel title={`Reels (${(d?.posts || []).length})`} bodyClass="p-0">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-[12px]">
            <thead className="text-left text-[10px] uppercase tracking-wider text-muted">
              <tr className="border-b border-line">
                <th className="px-3 py-2">Reel</th><th className="px-2">Status</th><th className="px-2">Data</th>
                {["Views", "Alcance", "Curtidas", "Coment.", "Compart.", "Salvos", "Engaj."].map((h) => <th key={h} className="px-2 text-right">{h}</th>)}
                <th className="px-3 text-right">Link</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {(d?.posts || []).map((x: any) => (
                <tr key={x.id} className="border-b border-line/60 hover:bg-neon/5">
                  <td className="px-3 py-1.5">
                    <div className="flex items-center gap-2">
                      {x.clip_thumb ? <img src={x.clip_thumb} alt="" className="h-10 w-6 object-cover" /> : <div className="h-10 w-6 bg-black" />}
                      <span className="text-neon-soft">#{x.clip_id}</span>
                      <span className="max-w-[220px] truncate text-muted">{x.clip_headline}</span>
                    </div>
                  </td>
                  <td className="px-2"><Status s={x.status} /></td>
                  <td className="px-2 text-muted">{fmtDate(x.published_at || x.scheduled_at)}</td>
                  {x.metrics ? (
                    <>
                      <td className="px-2 text-right" style={{ color: IG }}>{fmtNum(x.metrics.views)}</td>
                      <td className="px-2 text-right">{fmtNum(x.metrics.reach)}</td>
                      <td className="px-2 text-right">{fmtNum(x.metrics.likes)}</td>
                      <td className="px-2 text-right">{fmtNum(x.metrics.comments)}</td>
                      <td className="px-2 text-right">{fmtNum(x.metrics.shares)}</td>
                      <td className="px-2 text-right">{fmtNum(x.metrics.saves)}</td>
                      <td className="px-2 text-right text-neon">{x.metrics.engagement != null ? `${x.metrics.engagement}%` : "—"}</td>
                    </>
                  ) : <td colSpan={7} className="px-2 text-right text-muted">{x.status === "published" ? "aguardando coleta" : "—"}</td>}
                  <td className="px-3 text-right">{x.url ? <a href={x.url} target="_blank" rel="noreferrer" className="text-cyan-hud underline">abrir</a> : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
