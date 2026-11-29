# Funcionalidades concluídas, testes, limitações e custos

## Concluído e testado

| Módulo | Situação |
|---|---|
| Perfis múltiplos independentes (nicho, redes, cores, logo, horários, durações, estratégia, modo, etapas) | ✔ |
| Importação: arrastar/soltar, vários arquivos, pasta inteira (com subpastas), URL direta, extensão Chrome | ✔ |
| Duplicados por hash SHA-256 por perfil; metadados (duração, resolução, proporção, fps, áudio); miniaturas | ✔ |
| Análise: cenas (PySceneDetect), energia/silêncios do áudio, transcrição local (faster-whisper) | ✔ |
| Melhores momentos: heurística (gancho, energia, cenas, fala) + reordenação por IA; não corta frases | ✔ |
| Durações 15/30/45/60/90 s + personalizada; vídeos curtos usados inteiros | ✔ |
| Render 1080×1920 (480/720/1080p): Post estilo tweet, PNG com janela transparente, Fundo blur, Recorte 9:16 | ✔ |
| Rastreamento de rosto (OpenCV) com enquadramento suavizado; zoom dinâmico | ✔ |
| Legendas sincronizadas palavra a palavra: clássica, destaque amarelo, viral; posição/tamanho/cor | ✔ |
| Intro, CTA final, marca d'água/logo, música de fundo, normalização -14 LUFS, redução de ruído, fades | ✔ |
| Edição manual de qualquer corte (início/fim, frase, template, ajustes individuais) antes de publicar | ✔ |
| Textos por rede (título, descrição, hashtags, palavras-chave, CTA, capa, comentário fixado) com limites de cada rede | ✔ |
| Agenda: calendário, fila, melhores horários / data fixa / agora, intervalo, aprovação, reagendar, cancelar | ✔ |
| Anti-duplicidade (mesmo vídeo + mesma conta), limites diários, reagendamento com espera exponencial | ✔ |
| Publicação API: Instagram Reels, Facebook Reels, YouTube Shorts, TikTok (com OAuth e renovação de token) | ✔ implementado (ver nota) |
| Publicação assistida (pasta com vídeo + legenda + capa) para qualquer rede/conta | ✔ |
| Coleta de métricas pelas APIs + registro manual | ✔ |
| DARK INTELLIGENCE: por hora, dia, duração, plataforma; amostra mínima; modo exploração com 30% de testes | ✔ |
| Painel com KPIs, evolução, por plataforma, por perfil, melhores vídeos — só dados reais | ✔ |
| Modos manual / semiautomático / autônomo + autopiloto + botão PARAR TUDO | ✔ |
| Segurança: token local, CORS restrito, Host validado, credenciais criptografadas, logs, backup diário | ✔ |
| INICIAR_CORTEX_CLIPS.bat, INSTALAR.bat (Python, deps, FFmpeg, .env, atalho) | ✔ (escritos para Windows) |

### Testes realizados

- **17 testes automatizados** (`pytest`): FFprobe/miniatura; análise encontra o trecho de áudio alto num vídeo
  sintético; vídeo curto usado inteiro; legenda ASS com destaque e limites do corte; template não distorce vídeo
  vertical; render dos 3 layouts com saída 480×854 + áudio; limites de texto por rede; anti-duplicidade;
  horários sem dados ficam como hipótese/teste e respeitam posts/dia; Inteligência ignora horário com 1 post viral
  (amostra pequena); token obrigatório; bloqueio de Host estranho; importação + duplicado + prévia de template;
  URL `blob:` recusada; fluxo Instagram resumable completo (respostas simuladas); TikTok cai para privado quando
  não auditado; publicador reagenda em erro temporário e falha após 4 tentativas.
- **Teste de ponta a ponta no navegador** com os seus vídeos: criar perfil → importar pasta → “usar inteiro”
  (vertical) e “analisar e cortar” (16:9: 25 cenas, 3 cortes sugeridos) → renderizar → gerar textos → agendar →
  bloqueio de duplicado → exportação assistida → marcar publicado.

**Nota honesta:** as integrações por API foram escritas seguindo a documentação oficial atual e testadas com
respostas simuladas; **não foram executadas contra contas reais** (dependem das suas credenciais). Na primeira
conexão, publique um vídeo de teste em cada rede antes de ligar o modo autônomo.

Os `.bat` foram escritos para Windows mas este desenvolvimento rodou em Linux; o servidor e a interface são os
mesmos. Se algum passo do instalador falhar no seu PC, a mensagem indica o que fazer.

## Limitações conhecidas

- Instagram/Facebook: uso com contas que não são do app exige App Review da Meta.
- YouTube: sem auditoria do Google, uploads ficam **privados**; ~6 uploads/dia por projeto.
- TikTok: sem auditoria, posts **privados**; pode exigir redirect HTTPS (túnel).
- Pinterest, Threads, X e Kwai: publicação assistida nesta versão.
- Métricas do Facebook Reels variam conforme o tipo de Página; se a API não retornar, registre manualmente.
- Whisper em CPU: ~0,3–1× o tempo do vídeo com o modelo `small`; use `base` em PCs fracos.
- Emojis no template Post dependem da fonte do Windows (podem aparecer como quadrado).
- A extensão não baixa vídeos de páginas de redes sociais, `blob:` ou streams protegidos (por design).
- Celery/Redis não foram usados: a fila em threads + APScheduler atende uma máquina local sem serviços extras.
  Para vários servidores, trocar `services/jobs.py` por Celery é o ponto de expansão.

## Custos

| Item | Custo |
|---|---|
| Aplicativo, FFmpeg, OpenCV, PySceneDetect, Whisper local, SQLite | **Grátis** |
| APIs Meta, YouTube, TikTok | **Grátis** (sujeitas a aprovação/cota) |
| IA: Gemini (camada gratuita) ou Ollama local | **Grátis** |
| IA paga opcional (OpenAI etc.) | centavos por centena de legendas, conforme o provedor |
| API do X para publicar | Paga (não usada; assistido) |
| Túnel HTTPS (só se o TikTok exigir) | Cloudflare Tunnel gratuito |

## Fora do escopo por política das plataformas

Criação em massa de contas, troca de chips/aparelhos para burlar limites, alteração de vídeos para enganar a
detecção de conteúdo repetido e repostagem de conteúdo de terceiros sem autorização violam os termos das redes
e levam a bloqueio das contas — o sistema não automatiza nada disso. Ele trabalha com contas que você
administra legitimamente e com conteúdo próprio ou licenciado.
