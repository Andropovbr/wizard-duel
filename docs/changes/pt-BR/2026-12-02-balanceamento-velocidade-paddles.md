# Mudança: Balanceamento da Velocidade Vertical dos Paddles (Rodada 17)

## Objetivo

Aumentar a velocidade vertical dos paddles humanos (P0, P1) e da IA 1P de `1,0`
para uma média determinística de **`1,5` scanline/frame**, permitindo que tanto
o jogador humano quanto a IA alcancem trajetórias diagonais acentuadas da bola
(que chegam a `2,0` scanlines/frame verticais sob a aceleração progressiva das
Rodadas 15 e 16B) sem tornar a defesa infalível, sem adicionar RAM e sem
regredir ROM, VBLANK, Overscan ou estabilidade em 262 scanlines.

## Adicionado

- `src/constants.inc`:
  - `PADDLE_STEP_MIN = 1` (quadros ímpares de gameplay, bit 0 de `ai_timer` == 1)
  - `PADDLE_STEP_MAX = 2` (quadros pares de gameplay, bit 0 de `ai_timer` == 0)
- `tests/test_paddle_speed.py`: 9 testes automatizados executando a ROM montada
  no `tools/emu6502.py`, verificando a cadência exata `[1, 2, 1, 2]` (média
  `1,5`) para P0 e P1, resposta imediata no primeiro quadro em ambas as fases,
  inversão de direção sem inércia, parada imediata sem deslocamento involuntário
  ao soltar o joystick, clamping seguro nos limites `0..166` sem underflow ou
  overflow em passos de 1 e 2 scanlines, simetria exata P0/P1, deslocamento da
  IA de `6` scanlines por janela de 4 frames, clamping da IA nas bordas e
  estabilidade de 262 scanlines sob estresse com 2 jogadores em movimento + 2
  mísseis ativos/disparando + bola rápida em DUEL e SCORE.
- `docs/en/backlog.md` e `docs/pt-BR/backlog.md`: registrada a nota de evolução
  futura para **Rebatidas Extremas (expansão para 5 zonas de contato no
  paddle)**, sem implementação nesta rodada.

## Alterado

- `src/main.asm` (`UpdatePlayers`, `UpdateAI`, comentários em `VARS`):
  - Movido `INC ai_timer` de `UpdateAI` para o topo de `UpdatePlayers` para que
    `ai_timer` avance exatamente uma vez por quadro de gameplay tanto em 1P
    quanto em 2P (preservando a janela exata de reação de 4 frames da IA,
    `ai_timer & 3 == 0`).
  - Derivado o passo compartilhado do quadro (`1` em quadros ímpares, `2` em
    quadros pares, cadência `[1, 2, 1, 2]`, média exata `1,5` scanline/frame) a
    partir do bit 0 de `ai_timer` via `EOR #1; LSR; LDA #PADDLE_STEP_MIN; ADC #0`
    e salvo no scratch de VBLANK `evRow` (**zero bytes adicionais de RAM**).
  - Leitura única de `SWCHA` salva em `Y` (economizando 10 ciclos vs 4 leituras
    da porta) e movimento de P0/P1 mantido inline com `SEC; SBC evRow; BCS`
    (clamp `0`) e `CLC; ADC evRow; CMP #PLAYER_Y_MAX; BCC` (clamp `166`).
  - Atualizados `.doMoveUp` / `.doMoveDown` em `UpdateAI` para usar exatamente o
    mesmo passo `evRow` e o mesmo clamping de borda, mantendo inalterados o
    intervalo de reação (4 frames), `AI_DEADZONE`, perseguição direta da posição
    atual da bola (sem previsão de trajetória), retorno ao centro e supressão de
    disparos.
- `tests/test_ai.py` e `tests/test_ball_speed.py`: atualizadas 4 asserções de
  rodadas anteriores que fixavam explicitamente `1 px/frame`
  (`test_color_switch_selects_2p`, `test_2p_p1_responds_to_joystick_up_and_down`,
  `test_ai_max_speed_is_one_pixel_per_frame` ->
  `test_ai_max_speed_matches_balanced_paddle_speed` e
  `test_2p_controls_unchanged_during_accelerated_duel`) para refletir o novo
  requisito de `1,5` scanline/frame da Rodada 17.
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`,
  `docs/benchmarks/latest.md` e `docs/benchmarks/history.csv` atualizados.

## Raciocínio Técnico

### Solução com Zero RAM Extra: Fase Global Alternada vs. Acumulador Fracionário

Adicionar acumuladores fracionários individuais (`p0_suby`, `p1_suby`) ou um
byte compactado custaria `1..2` bytes de RAM RIOT além de inicialização e
manutenção extra. Reutilizar o bit 0 do `ai_timer` já existente (incrementado no
início de `UpdatePlayers`) entrega:

1. **Zero RAM adicional** (`97 / 128` bytes inalterados).
2. **Zero estado extra para resetar** (`ResetRally` já zera `ai_timer = 0`).
3. **Exatos `1,50` scanlines/frame** (`[1, 2, 1, 2]`, mesma cadência do nível 2
   de `ballFracTbl`): quaisquer 2 quadros contínuos deslocam exatamente `3`
   scanlines e toda janela de 4 frames da IA desloca exatamente `6` scanlines.
4. **Simetria estrita entre P0, P1 e IA:** em qualquer quadro de gameplay, P0,
   P1 e IA aplicam exatamente o mesmo passo (`1` ou `2`).
5. **Resposta imediata e zero drift:** todo quadro com joystick acionado move ao
   menos `1` scanline (nunca `0`), e soltar o joystick interrompe o movimento no
   mesmo instante.

### Preservação da Margem de VBLANK e Zero Crescimento de ROM

Uma primeira versão usando sub-rotinas compartilhadas `JSR MovePaddleUp` /
`JSR MovePaddleDown` adicionou `~55` ciclos antes de `PositionPlayers`,
ultrapassando uma fronteira de scanline de 76 ciclos por apenas `18` ciclos
(`626` vs `608`) e elevando `vblank_gameplay_work` de `4566` para `4642` (`+76`
ciclos, margem `298 -> 222`).

Ao ler `SWCHA` uma única vez em `Y` e manter o deslocamento inline em
`UpdatePlayers` (usando zero page `LDA P0Y` / `LDA P1Y` sem o overhead de
`JSR`/`RTS` e `zp,X`), o pior caso de `UpdatePlayers` caiu `42` ciclos
(`136 -> 94`), devolvendo `PositionPlayers` para antes da fronteira (`584 <= 608`)
e restaurando **`vblank_gameplay_work = 4566` ciclos (margem `+298`, zero
regressão)**. Todo o código adicionado (`~+55` bytes) coube na folga já
existente de `64` bytes do `ALIGN 256` antes de `ApplyBallRebound` (`$F500`),
mantendo o **uso de ROM em exatos `2576 / 4096` bytes (`+0` bytes)**.

### Análise de Balanceamento da IA 1P (Avaliação de Invencibilidade)

Medido diretamente na ROM montada (`tools/emu6502.py`, `MODE_SCORE`, sem alterar
nenhuma regra de decisão de `UpdateAI`):

| Velocidade da bola (`ball_hits`) | `vx` / `vy` (`SLOPE_DIAG`) | IA partindo do centro (`P1Y=83`, 56 disparos) | IA em posições variadas (`P1Y ∈ {10,83,156}`, 30 DIAG / 30 FLAT) |
| --- | --- | ---: | ---: |
| `0` | `1,00 px/f` / `1,00 sl/f` | `0 / 56` (`0,0%`) | DIAG `0/30` (`0,0%`), FLAT `0/30` (`0,0%`) |
| `3` | `1,25 px/f` / `1,25 sl/f` | `0 / 56` (`0,0%`) | DIAG `2/30` (`6,7%`), FLAT `0/30` (`0,0%`) |
| `6` | `1,50 px/f` / `1,50 sl/f` | `0 / 56` (`0,0%`) | DIAG `4/30` (`13,3%`), FLAT `4/30` (`13,3%`) |
| `9` | `1,75 px/f` / `1,75 sl/f` | **`24 / 56` (`42,9%`)** | DIAG **`21/30` (`70,0%`)**, FLAT `6/30` (`20,0%`) |
| `12` | `2,00 px/f` / `2,00 sl/f` | **`24 / 56` (`42,9%`)** | DIAG **`25/30` (`83,3%`)**, FLAT `8/30` (`26,7%`) |

**Conclusão:**
- A IA 1P **não** se torna invencível: a partir de `ball_hits >= 3` quando
  deslocada de posição, e de forma expressiva em `ball_hits >= 9..12` (quando
  `SLOPE_DIAG` atinge `1,75..2,00` scanlines/frame > `1,50`), o atraso de reação
  de 4 frames e a ausência de previsão de trajetória permitem superar a IA com
  rebatidas direcionais (`42,9%` partindo do centro e até `83,3%` quando
  deslocada).
- **Nuance observada (registrada sem ajustar dificuldade nesta rodada):** na
  faixa inicial mais lenta (`ball_hits = 0..2`, `1,00 px/frame`), a mobilidade
  de `1,50` scanlines/frame permite à IA alcançar praticamente todos os disparos
  padrão `1,00:1` e `0,25:1`, exigindo que o jogador sustente algumas rebatidas
  (ou pressione com mísseis em DUEL/SCORE) para abrir espaço. A futura expansão
  para **5 zonas com rebatidas extremas** (registrada em `docs/pt-BR/backlog.md`)
  pode oferecer jogadas estratégicas de tabela logo no início do rally caso se
  deseje ampliar esse leque em rodadas futuras.

### Abordagens Rejeitadas

- **Sub-rotinas compartilhadas `JSR MovePaddleUp` / `JSR MovePaddleDown`:**
  testadas e corretas funcionalmente com zero RAM extra, porém o custo de `24`
  ciclos de `JSR`/`RTS` em movimento simultâneo 2P cruzou a fronteira de
  scanline antes de `PositionPlayers` (`+76` ciclos no VBLANK). Substituídas
  por movimento inline e leitura única de `SWCHA` para manter `+0` regressão de
  VBLANK.
- **Acumuladores fracionários por paddle (`p0_suby`, `p1_suby`):** rejeitados
  porque reutilizar o bit 0 de `ai_timer` entrega a mesma cadência
  determinística de `1,5` scanline/frame com zero bytes extras de RAM e simetria
  absoluta entre P0, P1 e IA.

## Impacto de Timing

Antes (Rodada 16B, `4c4b73f`):
- Scanlines por quadro: `262 / 262`
- Pior caso do kernel / folga: `54 / 76` ciclos (`22` de folga)
- Trabalho VBLANK (menu): `2420` ciclos
- Trabalho VBLANK (pior gameplay): `4566` ciclos (`2p_high_x_2missiles`, margem `+298`)
- Loop de Overscan / pior pré-loop: `4` / `439` ciclos

Depois (Rodada 17):
- Scanlines por quadro: **`262 / 262`** (inalterado)
- Pior caso do kernel / folga: **`54 / 76` ciclos (`22` de folga)** (inalterado)
- Trabalho VBLANK (menu): **`2420` ciclos** (inalterado)
- Trabalho VBLANK (pior gameplay): **`4566` ciclos** (`2p_high_x_2missiles`, margem **`+298`**, inalterado)
- Loop de Overscan / pior pré-loop: **`4` / `439` ciclos** (inalterado)

## Impacto de Memória

Antes:
- ROM usada: `2576 / 4096` bytes (`1520` livres, `62,9%`)
- RAM usada: `97 / 128` bytes (`31` livres em hardware, `15` abaixo do teto de `112` bytes)

Depois:
- ROM usada: **`2576 / 4096` bytes (`+0` bytes; absorvido pela folga de `ALIGN 256`)**
- RAM usada: **`97 / 128` bytes (`+0` bytes; reaproveitamento de `ai_timer` bit 0 e scratch `evRow`)**

## Testes

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes de ROM).
- `python tools/test.py`: **371 testes executados, 0 falhas, 5 ignorados** (mocks POSIX no Windows), incluindo 9 novos testes em `tests/test_paddle_speed.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Limitações Conhecidas e Roteiro de Validação Manual no Stella

- **Playtest visual interativo na GUI do Stella não foi executado em sessão CLI
  headless:** a sensação subjetiva de controle e o ritmo dos rallies precisam
  ser validados manualmente no Stella:
  1. Abrir `stella build/wizard-duel.bin` com overlay de scanlines (`Alt+L`) e
     confirmar `262 (NTSC)` fixas em menu, 1P, 2P, DUEL e SCORE.
  2. Testar o movimento vertical de P0 e P1 em **2P (`COLOR`)**: verificar
     deslocamento suave e mais ágil (`1,5` scanline/frame), resposta imediata ao
     toque e na inversão de direção, parada seca ao soltar o joystick e clamping
     limpo no topo e na base.
  3. Testar alcançar rebatidas diagonais rápidas (`ball_hits >= 6`) com P0 e P1:
     confirmar que diagonais passam a ser alcançáveis com boa leitura sem tornar
     a velocidade máxima (`2,00 px/frame`) trivial.
  4. Alternar `COLOR/BW` para **1P (B/W)**: jogar rallies em DUEL e SCORE para
     confirmar que a IA se move na mesma velocidade de P0, mantém o atraso de
     reação de 4 frames, não dispara e continua superável conforme o rally
     acelera ou quando deslocada de canto.
  5. Estressar P0 + P1 em movimento contínuo simultâneo disparando ambos os
     mísseis repetidamente; confirmar ausência total de tremor ou variação de
     scanlines.

## Próximos Passos Lógicos

- Coletar feedback de playtest no Stella sobre o controle a `1,5` scanline/frame
  e o ritmo das partidas 1P/2P.
- Estudar futuramente as **Rebatidas Extremas (5 zonas de contato no paddle)**
  registradas em `docs/pt-BR/backlog.md` para jogadas de tabela usando as
  paredes superior e inferior da arena.
