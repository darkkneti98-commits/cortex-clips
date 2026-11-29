# DARK MEDIA ENGINE v2.0

Central de operações para **vários perfis dark**: importa vídeos, analisa com IA, corta os melhores trechos,
renderiza em 9:16 com template/legenda/logo, gera textos por rede, agenda nos melhores horários e publica
pelas **APIs oficiais** (ou prepara a publicação assistida). Roda 100% no seu Windows.

---

## 1. Instalação (uma vez)

1. Extraia a pasta `DARK_MEDIA_ENGINE` em um local fixo (ex.: `C:\DarkMediaEngine`). Evite pastas sincronizadas (OneDrive).
2. Dê dois cliques em **`INSTALAR.bat`**. Ele:
   - verifica o Python 3.11+ (instala com `winget` se faltar);
   - cria o ambiente `.venv` e instala as dependências (`requirements.txt`);
   - baixa o **FFmpeg** para `tools\ffmpeg` (ou usa o do PATH);
   - cria o `.env` com chaves de segurança aleatórias e o banco SQLite;
   - cria o atalho “Dark Media Engine” na área de trabalho.
3. Pronto. Node.js **não** é necessário — a interface já vem compilada em `frontend\dist`.

## 2. Uso diário

Clique em **`START_DARK_ENGINE.bat`** (ou no atalho). Ele verifica Python, dependências e FFmpeg,
inicia o servidor e abre `http://localhost:8765`. Mantenha a janela preta aberta; feche-a para desligar.

A navegação fica na barra lateral, em 11 telas agrupadas. No topo das telas de produção aparece o **fluxo de trabalho**
(Importar → Analisar → Editar → Aprovar → Agendar → Publicado → Resultados), com quantos itens esperam em cada etapa.
Clique em uma etapa para ir direto à tela dela.

| Etapa | Tela | O que fazer |
|---|---|---|
| 0 | **Meus perfis** | Crie o perfil (nome, nicho, redes, horários). O perfil escolhido no topo vale para todas as telas. |
| 1 | **Importação** | Arraste vídeos, importe uma pasta, uma URL direta ou use a extensão do Chrome. Cada envio vira um lote. |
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
4. Botão direito em um vídeo/link → **Enviar para Dark Media Engine**.

A extensão só envia **links diretos http(s) de arquivos**. Vídeos em `blob:`, streams (m3u8/DASH) ou páginas
de redes sociais são recusados — ela não contorna DRM, login ou proteções. Use apenas conteúdo próprio,
licenciado ou com download autorizado.

## 5. Estrutura

```
DARK_MEDIA_ENGINE/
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
├── INSTALAR.bat  START_DARK_ENGINE.bat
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
- Logs em `logs/dark_engine.log` (rotativos). Backup diário em `backups/` (inclui o `.env` — guarde com cuidado).
- Anti-duplicidade: o mesmo arquivo renderizado nunca é agendado duas vezes na mesma conta.
- Limites diários por conta (IG 50, FB 30, YouTube 6, TikTok 15 — ajustáveis) e reagendamento automático com espera exponencial.

## 8. Testes

```
.venv\Scripts\python.exe -m pytest tests -q
```

## 9. Desenvolvimento

`scripts\dev.bat` sobe o backend + Vite com recarga automática. `scripts\build_frontend.bat` recompila a interface.
Para servidor Linux: `docker compose up -d` (ver `docker-compose.yml`).
