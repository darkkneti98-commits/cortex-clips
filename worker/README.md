# Servidor de chaves do Cortex Clips

Cloudflare Worker `cortex-clips` (https://cortex-clips.darkkneti98.workers.dev), publicado pelo Workers Builds do Cloudflare a cada push na `main` (pasta raiz do build: `/worker`).

- `GET /v1/health` — estado e quais apps estão configurados
- `GET /v1/config` — IDs públicos dos apps (nunca os segredos)
- `POST /v1/{tiktok|youtube|meta}/token` — troca/renova tokens OAuth acrescentando o segredo do app

Segredos (Cloudflare → Worker → Settings → Variables and Secrets, tipo **Secret**):
`TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `META_APP_ID`, `META_APP_SECRET`, `META_CONFIG_ID` (opcional).

Testes: `npm test`.
