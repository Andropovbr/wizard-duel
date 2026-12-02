# Mudança: Rebatidas Direcionais da Bola em Três Zonas do Paddle (Rodada 16B)

## Objetivo

Implementar três trajetórias determinísticas para a bola, definidas pela região
vertical de contato no paddle (`topo`, `centro`, `base`), permitindo que o
jogador direcione intencionalmente as rebatidas e consiga desafiar a IA
defensiva de 1P sem introduzir aleatoriedade artificial, preservando a
estabilidade exata de 262 scanlines NTSC, o kernel visível de 54/76 ciclos e
todas as margens de timing das Rodadas 15 e 16A.

## Adicionado

- `src/constants.inc`:
  - `SLOPE_DIAG = 0` (trajetória diagonal 1,00:1 acoplada à aceleração horizontal progressiva).
  - `SLOPE_FLAT = 1` (trajetória quase horizontal 0,25:1 via acumulador vertical fracionário).
  - `ZONE_U_MAX = 18`, `ZONE_TOP_MAX = 5`, `ZONE_CENTER_MAX = 12` definindo a
    zona de contato com clamping `u = clamp((ball_y + 1) - paddle_y, 0, 18)`.
- `src/main.asm`:
  - Duas variáveis em zero page (`VARS`, +2 bytes de RAM, `$DF-$E0`):
    - `ball_slope` (`0 = SLOPE_DIAG`, `1 = SLOPE_FLAT`)
    - `ball_suby` (acumulador fracionário para `SLOPE_FLAT`)
  - `ballFracFlatTbl` (13 bytes: `$40, $50, $60, $70, $80` mapeados para
    `ball_hits = 0..12`, correspondendo exatamente a `0,25 * vx`).
  - `zoneTbl` (19 bytes, alinhada na mesma página de `ApplyBallRebound`):
    - `u = 0..5` -> `DIR_UP` (`$FF`)
    - `u = 6..12` -> `0` (marcador de centro: seleciona `SLOPE_FLAT` e preserva o `ball_dy` de entrada)
    - `u = 13..18` -> `DIR_DOWN` (`$01`)
- `tests/test_directional_rebound.py`: 15 testes automatizados de ponta a ponta
  executando a ROM montada no `tools/emu6502.py`, cobrindo as três zonas em P0 e
  P1, simetria, clamping nas extremidades (`u < 0` e `u > 18`), preservação do
  sinal de `ball_dy` no centro, reflexão espelhada nas paredes para passos de 1
  e 2 scanlines, acoplamento com a velocidade progressiva (`ball_hits = 0..12`),
  reset em `ResetRally` / `InitGame`, imunidade a contatos pelo lado errado e
  sobreposições multi-frame, imunidade a jogador morto, ausência de colisões
  perdidas entre velocidades e zonas, estabilidade de 262 scanlines em
  DUEL/SCORE/IA 1P/estresse e um teste de rally contra a IA 1P demonstrando que
  rebatidas de centro superam a defesa da IA.

## Alterado

- `src/constants.inc`:
  - `OVERSCAN_LOOP_COUNT` reduzido de `5` para `4` para que a versão equalizada
    de `ApplyBallRebound` ancore de forma limpa na janela `(K+380, K+456]` do
    overscan, com folga em ambas as bordas.
- `src/main.asm`:
  - `ResetRally`: restaura `ball_slope = SLOPE_DIAG` e `ball_suby = 0` junto com
    `ball_hits`, `ball_subx` e `ball_dy = DIR_DOWN`.
  - `UpdateBall`:
    - Preserva o carry horizontal (`0` ou `1` pixel extra vindo de `ball_subx`)
      em `X`, mantendo `ball_hits` limitado (`0..12`) em `Y`.
    - Em `SLOPE_DIAG`, calcula `step_y = 1 + X` (`1..2` scanlines/frame),
      mantendo a inclinação diagonal estritamente em `1,00:1` em todas as faixas
      de aceleração progressiva.
    - Em `SLOPE_FLAT`, soma `ballFracFlatTbl,Y` em `ball_suby` e avança `0` ou
      `1` scanline no overflow do carry (inclinação `0,25:1` em todas as faixas).
    - Substitui os quiques por igualdade exata nas paredes por reflexão espelhada
      em `BALL_Y_MIN` (`0`) e `BALL_Y_MAX` (`183`): ex. `182 + 2 -> 182`,
      `183 + 2 -> 181`, `1 - 2 -> 1`, `0 - 2 -> 2`.
  - `ApplyBallRebound`:
    - Alinhada a página (`ALIGN 256`) junto com `reboundTbl`, `reboundIncTbl` e
      `zoneTbl`, eliminando qualquer page crossing em branches ou leituras de tabela.
    - Quando `reboundIncTbl,Y == 1` (contato válido com inversão de direção em P0
      ou P1), seleciona `P0Y`/`P1Y` do paddle atingido, calcula `u` sem overflow
      de sinal (`clamp((ball_y + 1) - paddle_y, 0, 18)`), zera `ball_suby` e
      aplica `zoneTbl,X` (`topo`/`base` -> `SLOPE_DIAG` + `DIR_UP`/`DIR_DOWN`;
      `centro` -> `SLOPE_FLAT` + preservação de `ball_dy`).
    - Equaliza o caminho sem rebote (loop `LDX #12` = 70 ciclos) e adiciona um
      padding final compartilhado de 16 ciclos, mantendo toda chamada dentro de
      `117..127` ciclos (incluindo `RTS`).
- `tools/benchmark.py`:
  - Adicionado o cenário `SCORE_KO + rebound` `(1, 1, 1, 0x80, 0x80, 0, 0x40)` em
    `measure_overscan_worst()` para cobrir explicitamente a combinação mais pesada
    do overscan.
- `tests/test_ball.py`, `tests/test_memory.py`, `tests/test_rom.py`:
  - Atualizados `Mini6502` (`EOR #imm`, `INX`), expectativas de uso de RAM
    (`95 -> 97` bytes) e checagens de símbolos/faixa de RAM (`ball_slope`,
    `ball_suby`, `ballFracFlatTbl`, `zoneTbl`).
- `docs/benchmarks/latest.md`, `docs/benchmarks/history.csv`,
  `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`, `docs/en/timing.md` e
  `docs/pt-BR/timing.md` atualizados.

## Raciocínio Técnico

### Geometria das Zonas do Paddle e Clamping Sem Overflow de Sinal

Com `PLAYER_HEIGHT = 18` linhas (`paddle_y .. paddle_y + 17`) e `BALL_HEIGHT = 2`
linhas (`ball_y .. ball_y + 1`), definir `u = (ball_y + 1) - paddle_y` mapeia
todo o intervalo legal de sobreposição em `u ∈ [0, 18]`:

| Faixa de `u` | Região do paddle | Trajetória | `ball_slope` | `ball_dy` | Inclinação (`|vy/vx|`) |
| ------------ | ---------------- | ---------- | ------------ | --------- | ---------------------- |
| `0..5`       | Topo (6 linhas)  | Diagonal para cima | `SLOPE_DIAG` (0) | `DIR_UP` (`$FF`) | `1,00:1` |
| `6..12`      | Centro (7 linhas) | Quase horizontal | `SLOPE_FLAT` (1) | preservado | `0,25:1` |
| `13..18`     | Base (6 linhas)  | Diagonal para baixo | `SLOPE_DIAG` (0) | `DIR_DOWN` (`$01`) | `1,00:1` |

Como `ball_y` pode chegar a `183` e `paddle_y` pode estar em `0`, a diferença
sem sinal `(ball_y + 1) - paddle_y` chega a `184 > 127`. Testar o bit 7 (`BMI`)
interpretaria diferenças positivas grandes como negativas, fazendo clamp para `0`
(topo) em vez de `18` (base). Usar `SEC; SBC tempCount` e desviar pela flag
Carry do 6502 (`BCS .uNonNeg`) evita qualquer wrap de 8 bits com sinal: Carry
limpo significa `ball_y + 1 < paddle_y` (clamp em `0`), Carry setado significa
diferença não negativa sem sinal (compara `CMP #ZONE_U_MAX` e faz clamp em `18`).

### Acoplamento da Velocidade Vertical à Aceleração Horizontal Progressiva

Manter um passo vertical fixo de 1 scanline enquanto a velocidade horizontal
dobra de `1,00` para `2,00` px/frame achataria as diagonais à medida que o rally
acelera. Em vez disso, `UpdateBall` reaproveita o carry horizontal já produzido
por `ball_subx + ballFracTbl,Y` (salvo em `X = 0/1`): em `SLOPE_DIAG`, o passo
vertical é `1 + X` scanlines/frame (`1,00:1` em todas as faixas); em
`SLOPE_FLAT`, `ballFracFlatTbl,Y` (`$40, $50, $60, $70, $80` = `0,25 * vx`) é
acumulado em `ball_suby`. Como `ball_dy` é preservado no centro e nunca vira `0`,
a bola jamais fica presa em um loop puramente horizontal.

### Reflexão Espelhada nas Paredes

Em velocidades mais altas (`ball_hits >= 3`), `SLOPE_DIAG` executa passos
verticais de 2 scanlines com frequência. Um teste de igualdade simples
(`CMP #BALL_Y_MAX`) perderia `182 + 2 = 184` ou achataria `183 + 2 -> 183`,
gerando travamento de frame ou linha fora da arena. A reflexão espelhada dobra o
excesso de volta para `[0, 183]`:

- Parede inferior (`new_y > 183`): `ball_y = 2 * BALL_Y_MAX - new_y` (`366 - new_y`,
  calculado como `EOR #$FF; CLC; ADC #111`, pois `(255 - new_y) + 111 = 366 -
  new_y`) e `ball_dy = DIR_UP`.
- Parede superior (`ball_y - step < 0`, borrow / Carry limpo): `ball_y = 0 - new_y`
  (`EOR #$FF; CLC; ADC #1`) e `ball_dy = DIR_DOWN`.

### Reancoragem do Overscan (`OVERSCAN_LOOP_COUNT = 5 -> 4`)

Antes da Rodada 16B, o primeiro `STA WSYNC` de `OverscanWait` caía em
`K+326..K+360` (pior caso teórico `K+369`) dentro da janela `(K+304, K+380]`,
deixando apenas ~11–20 ciclos de folga abaixo de `K+380`. Adicionar o cálculo de
zona em `ApplyBallRebound` (~50–64 ciclos) empurrou cenários pesados do overscan
(`DUEL_all + rebound`, `SCORE_KO + rebound`) para além de `K+380`, gerando
quadros de 263 scanlines.

Em vez de comprimir desvios frágeis abaixo de `K+380`, alinhamos
`ApplyBallRebound` a página (`ALIGN 256`), equalizamos o caminho sem rebote
(`70` ciclos via loop `LDX #12`) com um padding comum de `16` ciclos e reduzimos
`OVERSCAN_LOOP_COUNT` de `5` para `4`. Todos os caminhos agora caem em
**`K+393..K+439`** dentro de `(K+380, K+456]`, com `>= 13` ciclos acima de
`K+380` e `>= 17` ciclos abaixo de `K+456`.

### Abordagens Rejeitadas

- **Tentar encaixar o cálculo de zona na janela antiga de `OVERSCAN_LOOP_COUNT = 5`
  `(K+304, K+380]`:** rejeitada porque `SCORE_KO + rebound` ultrapassava `K+410`,
  tornando impossível ficar abaixo de `K+380` sem alterar `ProcessHitEffects` ou
  `ProcessCollisions`.
- **Clamping de `u` com sinal (`BMI`):** rejeitado porque `ball_y - paddle_y`
  pode exceder `127` quando a bola está bem abaixo do paddle, causando wrap para
  valor negativo e classificando contatos inferiores como topo.
- **`CPY #4` em `ApplyBallRebound`:** substituído por `TYA; CMP #4` porque
  `tools/emu6502.py` não implementa o opcode `$C0` (`CPY #imm`), mantendo o
  emulador inalterado e fora do escopo da mudança.

## Impacto de Timing

Antes (baseline da Rodada 16A, `ff331f1`):
- Scanlines por quadro: `262` (`19912` ciclos)
- Pior caso do kernel: `54 / 76` ciclos (melhor `38`, folga `22`)
- Trabalho VBLANK (menu): `2420` ciclos
- Trabalho VBLANK (pior gameplay): `4566` ciclos (`2p_high_x_2missiles`, margem `+298`)
- Loop de Overscan: `5` (pior pré-loop `360` ciclos, janela `(304, 380]`)

Depois (Rodada 16B):
- Scanlines por quadro: **`262` (`19912` ciclos)** em todos os cenários de menu, gameplay, rebote, KO e estresse
- Pior caso do kernel: **`54 / 76` ciclos** (inalterado)
- Trabalho VBLANK (menu): **`2420` ciclos** (inalterado)
- Trabalho VBLANK (pior gameplay): **`4566` ciclos** (`2p_high_x_2missiles`, margem **`+298`**, inalterado — `UpdateBall` executa antes do `STA WSYNC` inicial de `PositionPlayers`)
- Loop de Overscan: **`4`** (todos os caminhos em `393..439` ciclos dentro de `(380, 456]`, pior caso `439` ciclos em `SCORE_KO + rebound`)

## Impacto de Memória

Antes:
- ROM usada: `2320 / 4096` bytes (`1776` livres, `56,6%`)
- RAM usada: `95 / 128` bytes (`33` livres em hardware, `17` abaixo do teto de `112` bytes do projeto)

Depois:
- ROM usada: **`2576 / 4096` bytes (`+256` bytes pelo `ALIGN 256` de `ApplyBallRebound`, `1520` livres, `62,9%`)**
- RAM usada: **`97 / 128` bytes (`+2` bytes: `ball_slope`, `ball_suby`; `31` livres em hardware, `15` abaixo do teto de `112` bytes do projeto)**

## Testes

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes de ROM).
- `python tools/test.py`: **362 testes executados, 0 falhas, 5 ignorados** (mocks POSIX no Windows), incluindo 15 novos testes em `tests/test_directional_rebound.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Limitações Conhecidas e Roteiro de Validação Manual no Stella

- **Validação visual interativa na GUI do Stella não foi executada em sessão CLI
  headless:** as validações automatizadas cobriram física/timing no `emu6502.py`
  e `stella -rominfo`, portanto a sensação de controle e a inspeção visual no
  Stella devem ser confirmadas manualmente com este roteiro:
  1. Abrir `stella build/wizard-duel.bin` com overlay de scanlines (`Alt+L`) e
     confirmar `262 (NTSC)` fixas em `STATE_MENU` e em jogo ativo.
  2. Entrar em `MODE_DUEL` (`RESET`) em 2P (`COLOR`) e acertar a bola
     intencionalmente com o **topo** de P0 (bola sobe em diagonal), **centro**
     (bola segue quase horizontal mantendo sua inclinação vertical suave) e
     **base** (bola desce em diagonal). Repetir em P1 para confirmar simetria.
  3. Deixar um rally acelerar (6+ rebatidas) e confirmar que as diagonais
     mantêm ângulo ~45° em alta velocidade e quicam limpo nas paredes superior
     e inferior sem grudar nem vazar.
  4. Alternar `COLOR/BW` para **1P (B/W)** e testar mira pelo centro e pelas
     pontas contra a IA defensiva, confirmando que rebatidas direcionais criam
     oportunidades reais de pontuar sobre a IA.
  5. Testar `MODE_DUEL` e `MODE_SCORE` passando por gols, KOs e `ResetRally`,
     confirmando que a trajetória volta ao saque diagonal inicial e que as `262`
     scanlines nunca oscilam.

## Próximos Passos Lógicos

- Coletar feedback de playtest visual sobre a sensação das três zonas (`0..5`,
  `6..12`, `13..18`) e da inclinação `0,25:1` contra a IA de 1P antes de decidir
  ajustes de proporção ou novas mecânicas nas próximas rodadas.
