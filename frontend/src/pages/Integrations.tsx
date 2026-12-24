import { useEffect, useState } from "react";
import { useApp } from "../App";
import { Account, api, PLATFORM_COLOR, PLATFORM_LABEL, PlatformInfo } from "../services/api";
import { Empty, Field, Panel, Seg, Status, Toggle, usePoll, useToast } from "../components/ui";

const APP_FIELDS: Record<string, { key: string; label: string }[]> = {
  meta: [{ key: "client_id", label: "App ID (Meta)" }, { key: "client_secret", label: "App Secret" },
    { key: "config_id", label: "ID da configuração (Login p/ Empresas)" }],
  youtube: [{ key: "client_id", label: "Client ID (Google OAuth)" }, { key: "client_secret", label: "Client Secret" }],
  tiktok: [{ key: "client_key", label: "Client Key" }, { key: "client_secret", label: "Client Secret" }],
};
const APP_LABEL: Record<string, string> = { meta: "Meta (Instagram + Facebook)", youtube: "Google / YouTube", tiktok: "TikTok for Developers" };

export default function Integrations() {
  const { current } = useApp();
  const toast = useToast();
  const [plats, reloadPlats] = usePoll(() => api.get<PlatformInfo[]>("/api/integrations/platforms"), 0);
  const [accounts, reload] = usePoll(() => current ? api.get<Account[]>(`/api/integrations/accounts?profile_id=${current.id}`) : Promise.resolve([]), 6000, [current?.id]);
  const [vals, setVals] = useState<Record<string, Record<string, string>>>({});
  const [newPlat, setNewPlat] = useState("instagram");

  useEffect(() => {
    const h = (e: MessageEvent) => { if (e.data === "dme-oauth-done") { reload(); toast("Retorno da autorização recebido", "info"); } };
    window.addEventListener("message", h); return () => window.removeEventListener("message", h);
  }, [reload, toast]);

  if (!current) return <Empty title="Crie um perfil primeiro" />;
  const apps = ["meta", "youtube", "tiktok"];
  const relayApps = apps.filter((k) => plats?.some((p) => p.app_key === k && p.relay && !p.app_configured));
  const saveApp = async (k: string) => {
    try { await api.put(`/api/integrations/apps/${k}`, { values: vals[k] || {} }); toast("Credenciais salvas (criptografadas)"); setVals({ ...vals, [k]: {} }); reloadPlats(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const removeApp = async (k: string) => {
    if (!confirm("Remover as suas chaves desta rede? O app volta a usar o servidor do Cortex Clips, quando disponível. Depois, reconecte a conta.")) return;
    try { await api.del(`/api/integrations/apps/${k}`); toast("Chaves removidas"); setVals({ ...vals, [k]: {} }); reloadPlats(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const add = async () => {
    const info = plats?.find((p) => p.platform === newPlat);
    await api.post("/api/integrations/accounts", { profile_id: current.id, platform: newPlat, publish_mode: info?.api ? "api" : "assisted" });
    reload();
  };
  const connect = async (a: Account) => {
    try { const r = await api.post<{ url: string }>(`/api/integrations/accounts/${a.id}/connect`); window.open(r.url, "dme_oauth", "width=620,height=760"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const patch = async (a: Account, body: any) => { await api.patch(`/api/integrations/accounts/${a.id}`, body); reload(); };
  const test = async (a: Account) => {
    try { const r = await api.post<{ identities: string[] }>(`/api/integrations/accounts/${a.id}/test`); toast(`OK: ${r.identities.join(", ")}`); reload(); }
    catch (e: any) { toast(e.message, "err"); reload(); }
  };

  return (
    <div className="space-y-5">
      <div>
        <p className="max-w-3xl text-[13px] text-ink2">Publicação apenas por APIs oficiais (OAuth 2.0). Redes sem API adequada usam <b className="text-neon-soft">publicação assistida</b>: o sistema prepara vídeo + legenda + capa numa pasta e você posta. Tokens ficam criptografados no seu computador.</p>
      </div>

      <Panel title={relayApps.length ? "1 · Conexão com as redes" : "1 · Apps de desenvolvedor (uma vez só, valem para todos os perfis)"}>
        {relayApps.length > 0 && (
          <p className="mb-3 text-[13px] text-ink2">Pronto para conectar pelo servidor do Cortex Clips: <b className="text-neon">{relayApps.map((k) => APP_LABEL[k]).join(", ")}</b>. Não precisa cadastrar nada: vá direto ao passo 2 e clique em <b>Conectar</b>.</p>
        )}
        <details open={relayApps.length === 0}>
        <summary className={`${relayApps.length ? "cursor-pointer text-[12px] text-muted" : "hidden"}`}>Avançado: usar o seu próprio app de desenvolvedor</summary>
        <div className="mt-3 grid gap-4 lg:grid-cols-3">
          {apps.map((k) => {
            const p = plats?.find((x) => x.app_key === k);
            const relevant = plats?.filter((x) => x.app_key === k) || [];
            return (
              <div key={k} className="rounded-ctl border border-line p-3">
                <div className="mb-2 flex items-center justify-between"><span className="font-semibold text-[11px] text-neon-soft">{APP_LABEL[k]}</span>
                  <span className={`text-[10px] ${p?.app_configured || p?.relay ? "text-neon" : "text-muted"}`}>{p?.app_configured ? "● app próprio" : p?.relay ? "● servidor Cortex Clips" : "○ pendente"}</span></div>
                <div className="space-y-2">
                  {APP_FIELDS[k].map((f) => <Field key={f.key} label={f.label}><input className="inp" type={f.key.includes("secret") ? "password" : "text"} placeholder={p?.app_preview?.[f.key] || ""}
                    value={vals[k]?.[f.key] || ""} onChange={(e) => setVals({ ...vals, [k]: { ...(vals[k] || {}), [f.key]: e.target.value } })} /></Field>)}
                  <button className="btn w-full" onClick={() => saveApp(k)}>Salvar</button>
                  {p?.app_configured && <button className="btn btn-danger w-full" onClick={() => removeApp(k)}>Remover minhas chaves</button>}
                </div>
                <div className="mt-2 space-y-1 text-[11px] text-muted">
                  {relevant.map((r) => <div key={r.platform}>Redirect {PLATFORM_LABEL[r.platform]}: <code className="select-all break-all text-cyan-hud">{r.redirect_uri}</code></div>)}
                  <div>{relevant[0]?.notes}</div>
                </div>
              </div>
            );
          })}
        </div>
        </details>
      </Panel>

      <Panel title={`2 · Contas do perfil ${current.name}`} right={
        <div className="flex gap-2"><select className="inp !w-40 !py-1" value={newPlat} onChange={(e) => setNewPlat(e.target.value)}>
          {(plats || []).map((p) => <option key={p.platform} value={p.platform}>{p.label}{p.api ? "" : " (assistido)"}</option>)}</select>
          <button className="btn btn-primary" onClick={add}>＋ Adicionar</button></div>}>
        {(accounts || []).length === 0 ? <Empty title="Nenhuma conta vinculada">Adicione as redes deste perfil. Para Instagram/Facebook/YouTube/TikTok você conecta via login oficial; para as demais, o modo assistido já funciona sem configuração.</Empty> : (
          <div className="grid gap-3 lg:grid-cols-2">
            {accounts!.map((a) => {
              const info = plats?.find((p) => p.platform === a.platform);
              return (
                <div key={a.id} className="rounded-ctl border border-line p-3" style={{ borderLeft: `3px solid ${PLATFORM_COLOR[a.platform]}` }}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[12px] tracking-wider" style={{ color: PLATFORM_COLOR[a.platform] }}>{PLATFORM_LABEL[a.platform]}</span>
                    <span className="truncate text-[13px] text-neon-soft">{a.display_name}</span>
                    <span className="ml-auto"><Status s={a.status} /></span>
                  </div>
                  {info?.api && <div className="mt-2"><Seg value={a.publish_mode} onChange={(v) => patch(a, { publish_mode: v })} options={[{ v: "api", l: "API oficial" }, { v: "assisted", l: "Assistido" }]} /></div>}
                  {!info?.api && <p className="mt-2 text-[11px] text-muted">{info?.notes}</p>}
                  {a.status === "choose" && (
                    <div className="mt-2"><span className="lbl">Escolha a conta/página</span>
                      <select className="inp" defaultValue="" onChange={async (e) => { await api.post(`/api/integrations/accounts/${a.id}/select`, { identity_id: e.target.value }); reload(); }}>
                        <option value="" disabled>— selecione —</option>{a.choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
                  )}
                  {a.last_error && <div className="mt-2 border border-danger/40 bg-danger/10 p-1.5 text-[11px] text-[#ffb3c0]">{a.last_error}</div>}
                  {a.platform === "facebook" && a.publish_mode === "api" && (
                    <div className="mt-2 rounded-ctl border border-line p-2">
                      <Toggle checked={!!a.extra.stories} onChange={(v) => patch(a, { extra: { stories: v } })}
                        label={<span>Postar também como <b className="text-ink">Story</b> da Página <span className="text-[11px] text-muted">· cada vídeo novo vira Reel + Story (até 60 s)</span></span>} />
                      <Toggle checked={!!a.extra.auto_comment} onChange={(v) => patch(a, { extra: { auto_comment: v } })}
                        label={<span><b className="text-ink">Primeiro comentário</b> automático <span className="text-[11px] text-muted">· a Página comenta uma pergunta assim que o Reel sai</span></span>} />
                      <Toggle checked={!!a.extra.auto_reply} onChange={(v) => patch(a, { extra: { auto_reply: v } })}
                        label={<span><b className="text-ink">Responder comentários</b> sozinho <span className="text-[11px] text-muted">· respostas curtas e variadas; ignora links e spam</span></span>} />
                      {a.extra.auto_reply && (
                        <label className="mt-1 flex items-center gap-2 text-[12px] text-ink2">Responder durante
                          <select className="inp !w-auto" value={a.extra.reply_window_h || 1} onChange={(e) => patch(a, { extra: { reply_window_h: Number(e.target.value) } })}>
                            {[1, 2, 3, 6, 12, 24].map((h) => <option key={h} value={h}>{h}h</option>)}
                          </select> depois de publicar</label>
                      )}
                      <p className="mt-1 text-[11px] text-muted">Comentários e respostas precisam da permissão “pages_manage_engagement”: se falhar, clique em Reconectar.</p>
                    </div>
                  )}
                  {a.publish_mode === "api" && info?.api && (
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      {a.platform === "youtube" && (
                        <Field label="Privacidade">
                          <select className="inp" value={a.extra.privacy || (a.platform === "youtube" ? "public" : "PUBLIC_TO_EVERYONE")} onChange={(e) => patch(a, { extra: { privacy: e.target.value } })}>
                            {a.platform === "youtube" ? <><option value="public">Público</option><option value="unlisted">Não listado</option><option value="private">Privado</option></> :
                              <><option value="PUBLIC_TO_EVERYONE">Público</option><option value="FOLLOWER_OF_CREATOR">Seguidores</option><option value="SELF_ONLY">Somente eu</option></>}
                          </select></Field>)}
                      {a.platform === "tiktok" && <p className="text-[11px] text-muted">No TikTok você escolhe quem pode ver em cada vídeo, na tela de confirmação antes de publicar.</p>}
                      <Field label={`Limite/24h (padrão ${info.daily_limit})`}><input type="number" className="inp" defaultValue={a.extra.daily_limit || ""} placeholder={String(info.daily_limit)} onBlur={(e) => e.target.value && patch(a, { extra: { daily_limit: Number(e.target.value) } })} /></Field>
                    </div>
                  )}
                  <div className="mt-3 flex flex-wrap gap-2">
                    {info?.api && a.publish_mode === "api" && <button className="btn btn-primary" onClick={() => connect(a)}>{a.has_credentials ? "↻ Reconectar" : "Conectar"}</button>}
                    {a.has_credentials && <button className="btn" onClick={() => test(a)}>Testar</button>}
                    <button className="btn btn-danger ml-auto" onClick={async () => { if (confirm("Remover conta?")) { await api.del(`/api/integrations/accounts/${a.id}`); reload(); } }}>Remover</button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      <Panel title="Situação das plataformas">
        <div className="grid gap-2 text-[12px] md:grid-cols-2">
          {(plats || []).map((p) => (
            <div key={p.platform} className="flex gap-3 rounded-ctl border border-line p-2">
              <span className="w-24 shrink-0" style={{ color: PLATFORM_COLOR[p.platform] }}>{p.label}</span>
              <span className={p.api ? "text-neon" : "text-[#c9a7ff]"}>{p.api ? "API" : "Assistido"}</span>
              <span className="text-muted">{p.notes}</span>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
