# Manual de configuração das APIs

Tudo é feito em **Integrações** no app. Você cadastra o app de desenvolvedor **uma vez** (vale para todos os
perfis) e depois conecta a conta de cada perfil com o login oficial da rede. O app mostra o **URI de
redirecionamento** exato para colar no painel de cada rede — por padrão
`http://localhost:8765/api/integrations/oauth/callback/<rede>`.

> Verificado em novembro/2026 na documentação oficial. As redes mudam regras com frequência; se algo falhar,
> a mensagem de erro da API aparece na conta e no console J.A.R.V.I.S.

---

## Instagram Reels + Facebook Reels (Meta)

**Requisitos:** conta Instagram **Profissional (Business)** vinculada a uma **Página do Facebook**.

1. Acesse developers.facebook.com → *Meus apps* → **Criar app** → tipo *Empresa*.
2. Adicione os produtos **Login do Facebook** e **API do Instagram (com Login do Facebook)**.
3. Em *Login do Facebook → Configurações*, cole os URIs de redirecionamento de **instagram** e **facebook** mostrados no app.
4. Em *Configurações → Básico*, copie **ID do app** e **Chave secreta** → cole em Integrações → *Meta*.
5. No perfil: Integrações → Adicionar → Instagram (e/ou Facebook) → **Conectar** → faça login e autorize.
   Se houver várias páginas, escolha qual usar.

Permissões pedidas: `pages_show_list, pages_read_engagement, pages_manage_posts, read_insights,
business_management, instagram_basic, instagram_content_publish, instagram_manage_insights`.

- **Modo desenvolvimento:** funciona imediatamente para contas que tenham papel no app (administrador/testador).
- **Uso com contas de terceiros:** exige *App Review* da Meta (costuma levar semanas).
- **Limites:** Instagram 100 posts via API por 24 h; Facebook 30 reels por 24 h por Página.
- **Fluxo usado:** Instagram — contêiner `REELS` com `upload_type=resumable`, envio para `rupload.facebook.com`,
  espera `status_code=FINISHED`, `media_publish`. Facebook — `video_reels` start → upload → finish `PUBLISHED`.
- **Custo:** gratuito.

## YouTube Shorts (Google)

1. console.cloud.google.com → crie um projeto → *APIs e serviços* → ative **YouTube Data API v3**.
2. *Tela de consentimento OAuth*: tipo Externo, adicione seu e-mail como **usuário de teste**.
3. *Credenciais* → **ID do cliente OAuth** → tipo **Aplicativo da Web** → URI de redirecionamento = o mostrado no app.
4. Cole Client ID e Client Secret em Integrações → Google/YouTube. Conecte a conta do perfil.

- **Cota:** 10.000 unidades/dia por projeto; cada upload ≈ 1.600 → ~6 vídeos/dia. Dá para pedir aumento.
- **Importante:** projetos **não auditados** pelo Google só conseguem publicar como **privado**. Para público,
  solicite a auditoria (formulário “YouTube API Services – Audit and Quota Extension”).
- Shorts: vídeo vertical ≤ 3 min — o app adiciona `#Shorts` automaticamente.
- **Custo:** gratuito.

## TikTok

1. developers.tiktok.com → crie um app → adicione **Login Kit** e **Content Posting API** (habilite *Direct Post*).
2. Escopos: `user.info.basic`, `video.publish`, `video.list`. Cadastre o URI de redirecionamento.
   O TikTok pode exigir **HTTPS**: nesse caso use um túnel (ex.: `cloudflared tunnel --url http://localhost:8765`)
   e coloque a URL em `DME_PUBLIC_BASE_URL` no `.env`.
3. Cole Client Key e Client Secret em Integrações → TikTok e conecte.

- **Sem auditoria do TikTok, todo post fica PRIVADO (SELF_ONLY).** O app detecta isso e não falha.
- Limite: 6 inicializações de upload por minuto por usuário.
- **Custo:** gratuito.

## Redes em publicação assistida

| Rede | Motivo | O que o app faz |
|---|---|---|
| Pinterest | API v5 exige app aprovado para Pins de vídeo | Pasta pronta: `video.mp4`, `legenda.txt`, `capa.jpg` |
| Threads | API aceita vídeo só por URL pública | Idem (ou use `DME_PUBLIC_BASE_URL` numa versão futura) |
| X (Twitter) | Envio de mídia pela API é pago | Idem |
| Kwai | Sem API pública de publicação | Idem |

A pasta fica em `storage/exports/<perfil>/<data>_<rede>_post<ID>`. Depois de postar, cole o link na Agenda e
marque como publicado; registre as métricas que você vê no app da rede — elas alimentam a Inteligência.

## IA (textos e escolha de cortes)

Em **Sistema → Inteligência artificial**:

| Provedor | Custo | Como |
|---|---|---|
| **Google Gemini** | camada gratuita com limites diários | aistudio.google.com → *Get API key*. Modelo padrão `gemini-flash-latest` (use “Listar” para ver os disponíveis). |
| **Ollama (local)** | grátis, roda no seu PC | Instale o Ollama, `ollama pull llama3.1`, URL `http://localhost:11434/v1`, sem chave. |
| OpenAI / Groq / OpenRouter | pago por uso (Groq tem camada grátis) | URL base do provedor + chave. |

Sem IA o sistema continua funcionando: cortes pela heurística local e textos por regras simples (marcados “regra”).

**Transcrição (Whisper):** roda localmente com `faster-whisper`, grátis. O modelo é baixado na primeira análise
(`small` ≈ 460 MB). Com placa NVIDIA + CUDA é várias vezes mais rápido.
