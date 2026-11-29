import { useEffect, useState } from "react";
import { api } from "../services/api";
import { Modal, useToast } from "./ui";

// Tela de confirmação exigida pelo TikTok para publicação direta (Content Sharing Guidelines):
// conta de destino, privacidade sem padrão, interações desmarcadas, divulgação comercial,
// declaração de consentimento e prévia. Nada vai ao TikTok antes do clique em "Publicar".

type Review = {
  post_id: number; status: string; account: string;
  creator: { nickname: string; username: string | null; avatar: string | null };
  can_post: boolean; error_code: string | null; privacy_options: string[];
  comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean;
  max_duration: number | null; duration: number | null; video_url: string | null; title: string;
  saved: Record<string, any>;
};

const PRIVACY: Record<string, string> = {
  PUBLIC_TO_EVERYONE: "Todos", MUTUAL_FOLLOW_FRIENDS: "Amigos", FOLLOWER_OF_CREATOR: "Seguidores", SELF_ONLY: "Somente eu",
};
const MUSIC = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en";
const BC_POLICY = "https://www.tiktok.com/legal/page/global/bc-policy/en";

export default function TikTokReview({ postId, onClose, onDone }: { postId: number; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [d, setD] = useState<Review | null>(null);
  const [err, setErr] = useState("");
  const [title, setTitle] = useState("");
  const [privacy, setPrivacy] = useState("");
  const [comment, setComment] = useState(false);
  const [duet, setDuet] = useState(false);
  const [stitch, setStitch] = useState(false);
  const [commercial, setCommercial] = useState(false);
  const [yourBrand, setYourBrand] = useState(false);
  const [branded, setBranded] = useState(false);
  const [when, setWhen] = useState<"keep" | "now">("keep");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<Review>(`/api/posts/${postId}/tiktok`).then((r) => { setD(r); setTitle(r.title); }).catch((e) => setErr(e.message));
  }, [postId]);

  const tooLong = !!(d?.max_duration && d.duration && d.duration > d.max_duration);
  const needsChoice = commercial && !yourBrand && !branded;
  const privateBranded = commercial && branded && privacy === "SELF_ONLY";
  const canPublish = !!d && d.can_post && !tooLong && !!privacy && !needsChoice && !privateBranded && !!title.trim() && !busy;
  const label = !commercial ? null : branded ? "Seu vídeo será identificado como “Parceria paga”." : yourBrand ? "Seu vídeo será identificado como “Conteúdo promocional”." : null;

  const submit = async () => {
    setBusy(true);
    try {
      await api.post(`/api/posts/${postId}/tiktok`, {
        title, privacy_level: privacy, allow_comment: comment, allow_duet: duet, allow_stitch: stitch,
        commercial, your_brand: yourBrand, branded_content: branded, consent: true, when,
      });
      toast(when === "now" ? "Enviando ao TikTok. Pode levar alguns minutos para aparecer no seu perfil." : "Confirmado. Será publicado no horário agendado.");
      onDone();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  return (
    <Modal open onClose={onClose} title="Publicar no TikTok" wide>
      {err && <div className="border border-danger/40 bg-danger/10 p-3 text-[13px] text-[#ffb3c0]">{err}</div>}
      {!d && !err && <p className="p-4 text-muted">Consultando sua conta do TikTok…</p>}
      {d && (
        <div className="grid gap-5 p-1 md:grid-cols-[minmax(0,260px)_1fr]">
          <div>
            {d.video_url ? <video src={d.video_url} controls className="aspect-[9/16] w-full rounded-ctl border border-line bg-black object-contain" />
              : <div className="aspect-[9/16] w-full rounded-ctl border border-line bg-black" />}
            <p className="mt-1 text-[11px] text-muted">Prévia do vídeo que será enviado{d.duration ? ` · ${d.duration} s` : ""}</p>
          </div>

          <div className="space-y-4 text-[13px]">
            <div className="flex items-center gap-3 rounded-ctl border border-line p-3">
              {d.creator.avatar ? <img src={d.creator.avatar} alt="" className="h-10 w-10 rounded-full" /> : <div className="h-10 w-10 rounded-full bg-line" />}
              <div><div className="text-[11px] text-muted">Publicar na conta do TikTok</div>
                <div className="font-semibold">{d.creator.nickname}{d.creator.username ? <span className="font-normal text-muted"> @{d.creator.username}</span> : null}</div></div>
            </div>

            {!d.can_post && <div className="border border-warn/40 bg-warn/10 p-2 text-[12px]">O TikTok não deixa esta conta publicar agora ({d.error_code}). Tente de novo mais tarde.</div>}
            {tooLong && <div className="border border-danger/40 bg-danger/10 p-2 text-[12px]">Este vídeo tem {d.duration} s e sua conta aceita até {d.max_duration} s.</div>}

            <label className="block"><span className="lbl">Título e hashtags</span>
              <textarea className="inp min-h-[84px]" maxLength={2200} value={title} onChange={(e) => setTitle(e.target.value)} /></label>

            <label className="block"><span className="lbl">Quem pode ver este vídeo</span>
              <select className="inp" value={privacy} onChange={(e) => setPrivacy(e.target.value)}>
                <option value="" disabled>Escolha…</option>
                {d.privacy_options.map((o) => (
                  <option key={o} value={o} disabled={o === "SELF_ONLY" && commercial && branded}
                    title={o === "SELF_ONLY" && commercial && branded ? "Conteúdo de marca não pode ser privado." : undefined}>{PRIVACY[o] || o}</option>
                ))}
              </select></label>

            <div><span className="lbl">Permitir que os usuários</span>
              <div className="flex flex-wrap gap-4">
                {([["Comentem", comment, setComment, d.comment_disabled], ["Façam dueto", duet, setDuet, d.duet_disabled], ["Façam costura (Stitch)", stitch, setStitch, d.stitch_disabled]] as const).map(([l, v, set, off]) => (
                  <label key={l} className={`flex items-center gap-2 ${off ? "opacity-40" : ""}`} title={off ? "Desativado nas configurações da sua conta do TikTok" : undefined}>
                    <input type="checkbox" checked={v && !off} disabled={off} onChange={(e) => set(e.target.checked)} /> {l}
                  </label>
                ))}
              </div></div>

            <div className="rounded-ctl border border-line p-3">
              <label className="flex items-center justify-between gap-3"><span><b>Divulgar conteúdo comercial</b><br /><span className="text-[11px] text-muted">Ligue se este vídeo promove você, uma marca, um produto ou um serviço.</span></span>
                <input type="checkbox" checked={commercial} onChange={(e) => { setCommercial(e.target.checked); if (!e.target.checked) { setYourBrand(false); setBranded(false); } }} /></label>
              {commercial && <div className="mt-3 space-y-2">
                <label className="flex items-start gap-2"><input type="checkbox" checked={yourBrand} onChange={(e) => setYourBrand(e.target.checked)} />
                  <span><b>Sua marca</b><br /><span className="text-[11px] text-muted">Você está promovendo a si mesmo ou o seu próprio negócio.</span></span></label>
                <label className="flex items-start gap-2" title={privacy === "SELF_ONLY" ? "Conteúdo de marca não pode ser privado." : undefined}>
                  <input type="checkbox" checked={branded} disabled={privacy === "SELF_ONLY"} onChange={(e) => setBranded(e.target.checked)} />
                  <span className={privacy === "SELF_ONLY" ? "opacity-40" : ""}><b>Conteúdo de marca</b><br /><span className="text-[11px] text-muted">Você está promovendo outra marca ou um terceiro.</span></span></label>
                {privacy === "SELF_ONLY" && <p className="text-[11px] text-warn">Conteúdo de marca não pode ser privado.</p>}
                {label && <p className="text-[12px] text-neon">{label}</p>}
              </div>}
            </div>

            <div><span className="lbl">Quando</span>
              <div className="flex gap-4">
                <label className="flex items-center gap-2"><input type="radio" checked={when === "keep"} onChange={() => setWhen("keep")} /> No horário agendado</label>
                <label className="flex items-center gap-2"><input type="radio" checked={when === "now"} onChange={() => setWhen("now")} /> Agora</label>
              </div></div>

            <p className="text-[12px] text-ink2">
              {commercial && branded
                ? <>Ao publicar, você concorda com a <a className="underline" href={BC_POLICY} target="_blank" rel="noreferrer">Política de Conteúdo de Marca</a> e a <a className="underline" href={MUSIC} target="_blank" rel="noreferrer">Confirmação de Uso de Música</a> do TikTok.</>
                : <>Ao publicar, você concorda com a <a className="underline" href={MUSIC} target="_blank" rel="noreferrer">Confirmação de Uso de Música</a> do TikTok.</>}
            </p>

            <div className="flex items-center gap-2">
              <span title={needsChoice ? "Você precisa indicar se o seu conteúdo promove você, um terceiro ou os dois." : undefined}>
                <button className="btn btn-primary" disabled={!canPublish} onClick={submit}>{busy ? "Enviando…" : "Publicar"}</button>
              </span>
              <button className="btn" onClick={onClose}>Cancelar</button>
            </div>
            {needsChoice && <p className="text-[11px] text-warn">Você precisa indicar se o seu conteúdo promove você, um terceiro ou os dois.</p>}
            <p className="text-[11px] text-muted">Depois de enviado, o TikTok pode levar alguns minutos para processar o vídeo antes de ele aparecer no seu perfil. O andamento aparece aqui no Calendário.</p>
          </div>
        </div>
      )}
    </Modal>
  );
}
