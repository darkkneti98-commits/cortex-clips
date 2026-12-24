# Cortex Clips

**App gratuito para Windows que transforma os seus vídeos longos em cortes verticais com legenda e publica nas suas contas do Facebook, Instagram, YouTube e TikTok.** Roda no seu computador: vídeos, contas e chaves ficam no seu PC.

🌐 Site: https://darkkneti98-commits.github.io/cortex-clips/ · [Privacidade](https://darkkneti98-commits.github.io/cortex-clips/privacidade.html) · [Termos](https://darkkneti98-commits.github.io/cortex-clips/termos.html) · [Suporte](https://darkkneti98-commits.github.io/cortex-clips/suporte.html) · [English](https://darkkneti98-commits.github.io/cortex-clips/en/)

> Use só com vídeos que são seus ou que você tem autorização para publicar.

---

## 1. Instalação

1. Baixe **`CortexClips-Setup-<versão>.exe`** na página de [Releases](https://github.com/darkkneti98-commits/cortex-clips/releases/latest).
2. Abra o arquivo. Se o Windows mostrar *"O Windows protegeu o computador"*, clique em **Mais informações → Executar assim mesmo** (o instalador ainda não tem assinatura digital paga).
3. O instalador já traz Python, FFmpeg e todas as dependências. Não pede administrador; instala em `%LOCALAPPDATA%\Programs\Cortex Clips`.

O instalador é montado e testado automaticamente num Windows do GitHub Actions a cada mudança (`.github/workflows/release.yml`).

## 2. Uso diário

Abra o atalho **Cortex Clips** no Menu Iniciar (quem roda pelo código-fonte usa `INICIAR_CORTEX_CLIPS.bat`). Ele verifica Python, dependências e FFmpeg,
inicia o servidor e abre `http://localhost:8765`. Mantenha a janela preta aberta; feche-a para desligar.

A navegação fica na barra lateral, em 11 telas agrupadas. No topo das telas de produção aparece o **fluxo de trabalho**
(Importar → Analisar → Editar → Aprovar → Agendar → Publicado → Resultados), com quantos itens esperam em cada etapa.
Clique em uma etapa para ir direto à tela dela.

| Etapa | Tela | O que fazer |
|---|---|---|
| 0 | **Meus perfis** | Crie o perfil (nome, nicho, redes, horários). O perfil escolhido no topo vale para todas as telas. |
| 1 | **Importação** | Arraste vídeos, importe uma pasta, uma URL direta ou use a extensão do Chrome. Cada envio vira um lote. Vídeos já editados salvos em `Vídeos\Cortex Clips - prontos` entram sem nova edição e esperam a sua confirmação para o TikTok. |
| 2 | **Biblioteca de vídeos** | Filtre *Novos / Já editados*. Selecione e escolha **Analisar e cortar** (IA) ou **Usar inteiros**. |
| 3 | **Editor de vídeos** | Template, capa, legendas, logo e áudio. **Processar vídeos** renderiza em segundo plano. |
| 4 | **Inteligência artificial** | **Aprovação rápida**: assista, marque e aprove. **Editar textos**: ajuste título, legenda e hashtags. |
| 5 | **Calendário** | Agende (melhores horários, data/hora ou agora). Falhas aparecem no histórico com **Tentar de novo**. |
| 6 | **Redes sociais** | Conecte Instagram/Facebook/YouTube/TikTok (ver `docs/MANUAL_APIS.md`). Sem conexão = publicação assistida. |
| 7 | **Analytics** | Métricas reais por horário, dia, duração e plataforma, mais o painel do Instagram. |
| — | **Automações** | Modo de cada perfil, etapas do piloto automático, fila de processamento e **Parar tudo**. |
| — | **Configurações** | IA de textos, Whisper, qualidade, intervalos, backup e diagnóstico. |

O **Dashboard** mostra os números principais, o que precisa da sua atenção (com atalho para resolver),
as próximas publicações, o estado das integrações e a atividade recente.

**Parar tudo** (rodapé da barra lateral) interrompe na hora a publicação, o piloto automático e a fila de renderização.

## 3. Modos de funcionamento (por perfil)

- **Manual** — nada acontece sozinho.
- **Semiautomático** — o autopiloto analisa, corta, renderiza, escreve e agenda; cada post fica *aguardando aprovação*.
- **Autônomo** — igual, mas publica sozinho se a etapa “Publicar sem aprovação” estiver ligada.
Cada etapa (analisar, cortar, renderizar, textos, agendar, publicar) pode ser ligada/desligada no perfil.
O piloto automático roda a cada 10 min (configurável em Configurações; vale na hora, sem reiniciar).

## 4. Extensão do Chrome

1. Chrome → `chrome://extensions` → ative **Modo do desenvolvedor** → **Carregar sem compactação** → escolha a pasta `browser_extension`.
2. No app: **Configurações → Diagnóstico → Token de acesso → Mostrar**, copie.
3. Clique no ícone da extensão, cole o token, clique **Salvar/Conectar**, escolha o perfil.
4. Botão direito em um vídeo/link → **Enviar para Cortex Clips**.

A extensão só envia **links diretos http(s) de arquivos**. Vídeos em `blob:`, streams (m3u8/DASH) ou páginas
de redes sociais são recusados — ela não contorna DRM, login ou proteções. Use apenas conteúdo próprio,
licenciado ou com download autorizado.

## 5. Estrutura

```
CORTEX_CLIPS/
├── backend/            FastAPI + SQLAlchemy
│   ├── api/            rotas REST (perfis, biblioteca, publicação, integrações, sistema)
│   ├── core/           config (.env), segurança (Fernet + token), logs/console J.A.R.V.I.S.
│   ├── database/       engine SQLite/PostgreSQL
│   ├── models/         tabelas
│   ├── video_engine/   FFmpeg, análise (PySceneDetect, energia), Whisper, rostos (OpenCV), templates, legendas ASS, render
│   ├── ai_engine/      LLM (Gemini/OpenAI-compatível), melhores momentos, textos, DARK INTELLIGENCE
│   ├── integrations/   Instagram, Facebook, YouTube, TikTok + publicação assistida
│   ├── services/       fila de jobs, importação, publicador, autopiloto, backup
│   ├── scheduler/      APScheduler (publicação 30s, autopiloto, métricas, backup)
│   └── main.py
├── frontend/           React + TypeScript + Tailwind + Recharts (dist/ já compilado)
├── browser_extension/  Chrome Manifest V3
├── storage/            imports, processed, thumbnails, exports, templates, music, banco
├── docs/               MANUAL_APIS.md, FUNCIONALIDADES_E_LIMITES.md
├── tests/              pytest (17 testes)
├── logs/  backups/  config/  scripts/
├── .env.example  requirements.txt  docker-compose.yml
├── INSTALAR.bat  INICIAR_CORTEX_CLIPS.bat
```

## 6. Configuração (.env)

Gerado automaticamente. Principais chaves: `DME_PORT`, `DME_TIMEZONE`, `DME_RENDER_WORKERS` (renders simultâneos;
use 1 em PCs fracos, 3–4 em PCs fortes), `DME_WHISPER_MODEL` (`tiny`/`base` são mais rápidos, `small` é o padrão,
`medium` mais preciso), `DATABASE_URL` (PostgreSQL opcional), `DME_PUBLIC_BASE_URL` (só se usar túnel HTTPS).
Chaves de IA e das redes **não** ficam no .env: são salvas criptografadas no banco pela interface.

## 7. Segurança

- Servidor escuta só em `127.0.0.1`; cabeçalho `Host` validado (anti DNS-rebinding).
- Toda ação que altera dados exige o token `X-DME-Token`; CORS libera apenas a própria interface e a extensão.
- Tokens OAuth e chaves de API criptografados (Fernet) com a chave do `.env`.
- Logs em `logs/cortex_clips.log` (rotativos). Backup diário em `backups/` (inclui o `.env` — guarde com cuidado).
- Anti-duplicidade: o mesmo arquivo renderizado nunca é agendado duas vezes na mesma conta.
- Limites diários por conta (IG 50, FB 30, YouTube 6, TikTok 15 — ajustáveis) e reagendamento automático com espera exponencial.

## 8. Testes

```
.venv\Scripts\python.exe -m pytest tests -q
```

## 9. Desenvolvimento

`scripts\dev.bat` sobe o backend + Vite com recarga automática. `scripts\build_frontend.bat` recompila a interface.
Para servidor Linux: `docker compose up -d` (ver `docker-compose.yml`).
