# Mudança: Rebatidas Extremas com Cinco Zonas (Rodada 19B)

## Objetivo

Implementar o sistema de cinco zonas verticais de contato (`3/4/5/4/3`) com
inclinação extrema de `1,5:1` (`SLOPE_STEEP = 2`) e atualização da previsão
geométrica da IA (`PredictBallY`) recomendado no estudo técnico da Rodada 19A
(`docs/pt-BR/estudo-rebatidas-extremas.md`), permitindo jogadas intencionais de
tabela nas paredes superior e inferior sem alterar regras, mantendo `262`
scanlines exatas, kernel de `54/76` ciclos, zero aumento de RAM e zero aumento
líquido de ROM.

## Adicionado

- `src/constants.inc`:
  - `SLOPE_STEEP = 2` (razão vertical/horizontal `1,50:1`, `1..3` scanlines/frame).
  - `ZONE_EXT_TOP_MAX = 2`, `ZONE_MID_BOT_MAX = 15` (e atualização de
    `ZONE_TOP_MAX = 6`, `ZONE_CENTER_MAX = 11`).
- `src/main.asm`:
  - `zoneSlopeTbl` (`19` bytes em `$F57F` na página `$F5xx`, mapeando `u = 0..18`
    para `SLOPE_STEEP`, `SLOPE_DIAG` ou `SLOPE_FLAT`).
- `tools/benchmark.py`:
  - Adicionado o cenário `2p_high_x_steep_2missiles` (`ball_slope = SLOPE_STEEP`
    combinado com empilhamento de linhas + `PosObject` em X alto + 2 mísseis
    ativos) e atualizado `1p_ai_decision` para exercitar `SLOPE_STEEP` em
    `PredictBallY`.
- `tests/test_extreme_rebounds.py`: suíte dedicada dividida entre
  `TestExtremeReboundPhysics` e `TestExtremeReboundAIAndBalance`, cobrindo os 17
  itens de verificação sobre a ROM real montada.
- `docs/en/extreme-rebounds-study.md` e `docs/pt-BR/estudo-rebatidas-extremas.md`:
  estudo técnico da Rodada 19A versionado junto à implementação.

## Alterado

- `src/main.asm`:
  - `ApplyBallRebound` e `zoneTbl`: expandidos de 3 zonas (`6/7/6`) para 5 zonas
    simétricas (`3/4/5/4/3`) usando `zoneTbl` + `zoneSlopeTbl` (`+2` ciclos em
    rebatidas válidas -> pior Overscan `K+441 <= K+456`, preservando
    `OVERSCAN_LOOP_COUNT = 4`).
  - `UpdateBall`: mantida 100% contígua (sem `JSR` externo), generalizando o
    movimento vertical e a reflexão espelhada para `step_y ∈ {1, 2, 3}` via
    scratch `tempCount` e `(y_new EOR #$FF) + 111`. Em `SLOPE_STEEP`,
    `step_x == 2` produz `step_y = 3` (`CPX #2 -> Carry=1 -> TXA; ADC #0`) e
    `step_x == 1` alterna `ball_suby += $80` para produzir `1` ou `2` (`1 +
    Carry`), garantindo razão `1,50:1` exata e invariante à fase nas 5 faixas.
  - `PredictBallY` (`$F592..$F5DB`, página única `$F5xx`): estendida para
    reconhecer explicitamente as três inclinações (`SLOPE_DIAG -> dx`,
    `SLOPE_FLAT -> dx >> 2`, `SLOPE_STEEP -> dx + (dx >> 1)`), preservando
    `AI_PREDICT_X_MIN = 72`, reação de 4 frames, velocidade `1,5` sl/f,
    `AI_DEADZONE`, retorno ao centro e ausência de disparos.
- `tests/test_ball.py`, `tests/test_rom.py`, `tests/test_directional_rebound.py`, `tests/test_ai_prediction.py`:
  - Adicionado `TXA` (`$8A`) ao `Mini6502`; adicionado `zoneSlopeTbl` à checagem
    de símbolos; atualizadas 5 asserções de fronteira de zonas em
    `test_directional_rebound.py` da tabela de 3 zonas da Rodada 16B (`0..5`,
    `6..12`, `13..18`) para a tabela de 5 zonas da Rodada 19B (`0..2`, `3..6`,
    `7..11`, `12..15`, `16..18`); estendido `_ref_predict` em
    `test_ai_prediction.py` para as 3 inclinações e ajustado o teto direto de
    ciclos de `PredictBallY` de `<= 60` (despacho de 2 inclinações da Rodada
    18B) para `<= 71` (despacho de 3 inclinações da Rodada 19B).
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`, `docs/en/timing.md`,
  `docs/pt-BR/timing.md`, `docs/en/backlog.md`, `docs/pt-BR/backlog.md`,
  `docs/benchmarks/latest.md` e `docs/benchmarks/history.csv` atualizados.

## Raciocínio Técnico

### Mapa das Cinco Zonas (`u = clamp((ball_y + 1) - paddle_y, 0, 18)`)

| Zona | Intervalo `u` | Linhas | `ball_dy` | `ball_slope` | Razão (`|vy/vx|`) |
| --- | --- | ---: | --- | --- | ---: |
| Extremo superior | `0..2` | 3 | `DIR_UP` (`$FF`) | `SLOPE_STEEP` (2) | `1,50:1` |
| Superior intermediário | `3..6` | 4 | `DIR_UP` (`$FF`) | `SLOPE_DIAG` (0) | `1,00:1` |
| Centro | `7..11` | 5 | preservado | `SLOPE_FLAT` (1) | `0,25:1` |
| Inferior intermediário | `12..15` | 4 | `DIR_DOWN` (`$01`) | `SLOPE_DIAG` (0) | `1,00:1` |
| Extremo inferior | `16..18` | 3 | `DIR_DOWN` (`$01`) | `SLOPE_STEEP` (2) | `1,50:1` |

### Aritmética Fracionária `1,50:1` Invariante à Fase nas 5 Velocidades

Em todo período de 8 frames de `ballFracTbl`, a quantidade de frames com
`step_x == 1` é sempre par (`8, 6, 4, 2, 0`), qualquer que seja a fase inicial
de `ball_subx` (`$00, $40, $80, $C0`). Assim, `ball_suby += $80` completa um
número inteiro exato de pares `(1, 2)` a cada 8 frames enquanto `step_x == 2`
emite passos exatos de `3` scanlines:

| Faixa (`ball_hits`) | `vx` (px/f) | `SLOPE_STEEP vy` (sl/f) | `Δy / Δx` medido em 24 frames |
| --- | ---: | ---: | ---: |
| `0..2` | `1,00` | `1,500` (`[1,2]`) | `36 / 24 = 1,500000` |
| `3..5` | `1,25` | `1,875` (`1..3`) | `45 / 30 = 1,500000` |
| `6..8` | `1,50` | `2,250` (`1..3`) | `54 / 36 = 1,500000` |
| `9..11` | `1,75` | `2,625` (`1..3`) | `63 / 42 = 1,500000` |
| `12+` | `2,00` | `3,000` (`[3]`) | `72 / 48 = 1,500000` |

### `UpdateBall` Contígua Dentro dos 16 Bytes de Folga Pré-`$F500`

Substituir os casos específicos de `step_y ∈ {1, 2}` em `.moveVertical` por
`ADC tempCount` / `SBC tempCount` e `(A EOR #$FF) + 111` economizou `12` bytes,
e calcular `step_y = 3` via `CPX #2 -> Carry=1 -> TXA; ADC #0` limitou o
crescimento líquido de `UpdateBall` a **`+15` bytes** (`<= 16 B` de folga antes
de `ApplyBallRebound` em `$F500`). Já `zoneSlopeTbl` (`19 B`) e a `PredictBallY`
estendida (`74 B`) couberam em `$F500..$F5DB`, deixando `37 B` livres antes de
`ProcessHitEffects` (`$F600`), sem page crossings e com **`+0 B` de crescimento
total de ROM**.

### Precisão da Previsão da IA e Balanceamento

- **Precisão da previsão:** Validada diretamente contra a trajetória real de
  `UpdateBall` nas três inclinações (`SLOPE_FLAT`, `SLOPE_DIAG`, `SLOPE_STEEP`,
  `bx = 72..120`, todas as velocidades, com e sem reflexão): erro máximo **`<= 2`
  scanlines** (`<= 1` scanline a partir de `x = 72`), amplamente absorvido pelo
  paddle de 18 linhas.
- **Balanceamento em disparos extremos na ROM real (`hits ∈ {6, 12}`, `48`
  disparos em `P1Y ∈ {15, 83, 150}`):** `8` disparos são fisicamente impossíveis
  a `1,5` sl/f; dos `40` disparos extremos de tabela fisicamente alcançáveis, a
  IA atualizada defende **`26 / 40` (`65,0%`)** — corrigindo o colapso do
  fallback antigo de `0,25:1` e preservando `35,0%` dos disparos alcançáveis
  (+ `8` impossíveis de canto) como armas ofensivas reais para o jogador humano.

## Impacto de Timing

Antes (Rodada 18B, `1984e3b`):
- Scanlines por quadro: `262 / 262`
- Kernel pior caso / folga: `54 / 76` ciclos (`22` folga)
- Trabalho VBLANK (menu): `2420` ciclos
- Trabalho VBLANK 2P pior (`2p_high_x_2missiles`): `4566` ciclos (margem `+298`)
- Trabalho VBLANK 1P decisão IA (M0 voando, P0 mov.): `~3809..3917` ciclos (margem `+947..+1055`)
- Loop de Overscan / pior pré-loop: `4` / `439` ciclos (`(380, 456]`)

Depois (Rodada 19B):
- Scanlines por quadro: **`262 / 262`** (inalterado)
- Kernel pior caso / folga: **`54 / 76` ciclos (`22` folga)** (inalterado)
- Trabalho VBLANK (menu): **`2420` ciclos** (inalterado)
- Trabalho VBLANK 2P em `SLOPE_DIAG`/`FLAT` (`2p_high_x_2missiles`): **`4566` ciclos (margem `+298`, inalterado)**
- Trabalho VBLANK 2P pior absoluto incluindo `SLOPE_STEEP` (`2p_high_x_steep_2missiles`): **`4666` ciclos (margem `+198` ciclos)**
- Trabalho VBLANK 1P decisão IA (`SLOPE_STEEP`, M0 voando, P0 mov.): **`~3851..3885` ciclos (margem `+979..+1013` ciclos)**
- Loop de Overscan / pior pré-loop: **`4` / `441` ciclos** (`+2` ciclos em `SCORE_KO + rebound`, `15` ciclos abaixo de `K+456`)

## Impacto de Memória

Antes:
- ROM usada: `2576 / 4096` bytes (`1520` livres, `62,9%`)
- RAM usada: `97 / 128` bytes (`31` livres em hardware, `15` abaixo do teto de `112` bytes)

Depois:
- ROM usada: **`2576 / 4096` bytes (`+0` bytes; absorvido nas folgas existentes de `ALIGN 256`)**
- RAM usada: **`97 / 128` bytes (`+0` bytes; reutiliza `ball_slope = 2`, `ball_suby` e `tempCount`)**

## Testes

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes de ROM).
- `python tools/test.py`: **392 testes executados, 0 falhas, 5 ignorados** (mocks POSIX no Windows), incluindo 8 métodos abrangentes em `tests/test_extreme_rebounds.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4666`, `vblank_margin = 198`, `overscan_worst = 441`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Limitações Conhecidas e Roteiro de Validação Manual no Stella

- **Validação visual interativa na GUI do Stella pendente (não executada em CLI headless):**
  - As zonas extremas (`u = 0..2` e `16..18`) têm `3` linhas de contato (`1`
    rasante + `2` cheias); o playtest no Stella deve confirmar se a largura de
    `3` linhas é recompensadora no joystick/teclado ou se `4/3/5/3/4` seria
    preferível futuramente.
  - **Roteiro manual:**
    1. Abrir `stella build/wizard-duel.bin` com overlay de scanlines (`Alt+L`) e
       confirmar `262 (NTSC)` fixas em menu, 1P, 2P, DUEL e SCORE.
    2. Em 2P (`COLOR`), rebater a bola com a **ponta (`0..2` / `16..18`)**,
       **zona intermediária (`3..6` / `12..15`)** e **centro (`7..11`)**:
       confirmar cinco trajetórias distintas e jogadas intencionais de tabela
       nas paredes superior e inferior.
    3. Alternar `COLOR/BW` para **1P (B/W)**: testar rebatidas extremas de
       tabela contra a IA em velocidades baixas e altas; confirmar que a IA
       antecipa os quiques `1,5:1` após `x >= 72`, continuando superável por
       jogadas bem colocadas nas pontas.
    4. Estressar movimento contínuo 2P + disparo rápido dos dois mísseis durante
       rebatidas extremas em velocidade máxima; confirmar zero tremor ou variação
       de scanlines.
