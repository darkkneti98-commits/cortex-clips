# Design System — Dark Media Engine v2

Fonte da verdade: `frontend/tailwind.config.js` (tokens) e `frontend/src/index.css` (componentes base).
Componentes React em `frontend/src/components/ui.tsx`.

## Cores
| Token | Valor | Uso |
|---|---|---|
| `void` | #07090A | fundo do app |
| `panel` | #0C100E | cards e painéis |
| `panel2` | #121815 | superfície elevada, hover |
| `line` / `line2` | #1D2622 / #2A362F | bordas de cards / de controles |
| `ink` / `ink2` / `muted` | #E6EDE8 / #A9B6AE / #76857B | texto principal / secundário / terciário |
| `neon` | #39FF14 | destaque, ação principal, item ativo (usar com moderação) |
| `cyan-hud` | #2DD4EF | informação, "agendado" |
| `warn` | #F5B83D | pendência, aguardando |
| `danger` | #FF4D6A | erro, falha, ação destrutiva |

## Tipografia
- Interface: **Inter** (variável), 14px base; títulos de página 17px/600; títulos de card 13px/600.
- Números e códigos: **JetBrains Mono** com `tabular-nums`.
- Orbitron só no logotipo.

## Espaçamento e raios
- Grade de 4px (escala do Tailwind). Cards: padding 16px; distância entre blocos 20px.
- Raio: cards 10px (`rounded-card`), controles 7px (`rounded-ctl`), selos `rounded-full`.

## Componentes
- **Botões**: `.btn` (secundário), `.btn-primary` (neon, 1 por área), `.btn-danger`, `.btn-ghost`.
- **Campos**: `.inp` + `<Field label hint>`; foco com anel neon 3px.
- **Cards**: `<Panel title icon right>`; o traço neon no canto superior é o único elemento HUD.
- **Status**: `<Status s="…">` — selo arredondado com cor semântica (ver `STATUS` em ui.tsx).
- **Segmentado**: `<Seg>`; **Interruptor**: `<Toggle>`; **Modal**: `<Modal>` (fecha com Esc).
- **Carregamento**: `<Skeleton>` para blocos, `<Spinner>` para ações.
- **Mensagens**: `useToast()(msg, "ok" | "info" | "err")`.
- **Gráficos**: Recharts com `chartTheme` (grade `line`, eixos `muted`, tooltip `panel`). Só exibir gráfico quando há dados; caso contrário, `<Empty>`.

## Navegação
Barra lateral com 11 telas em 5 grupos. Telas de produção mostram a barra de fluxo
(Importar → Analisar → Editar → Aprovar → Agendar → Publicado → Resultados) com contadores reais vindos de `GET /api/system/overview`.
