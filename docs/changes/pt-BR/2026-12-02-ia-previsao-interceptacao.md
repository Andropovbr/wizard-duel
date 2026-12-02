# Mudança: IA com Previsão Geométrica de Interceptação (Rodada 18B)

## Objetivo

Implementar a previsão geométrica com limiar horizontal recomendada no estudo
técnico da Rodada 18A (`docs/pt-BR/estudo-ia-interceptacao.md`), permitindo que
a IA 1P (P1) antecipe o ponto de chegada da bola e reflexões nas paredes em
trajetórias diagonais rápidas, mantendo oportunidades reais de vitória para o
jogador humano, com zero RAM extra, zero crescimento de ROM e zero regressão de
VBLANK, Overscan ou kernel.

## Adicionado

- `src/constants.inc`:
  - `AI_P1_INTERCEPT_X = PLAYER2_X + 2` (`138`, primeiro pixel aceso de contato de `PADDLE_BITS` de P1).
  - `AI_PREDICT_X_MIN = 72` (limiar horizontal a partir do qual a previsão geométrica é ativada).
- `src/main.asm`:
  - `PredictBallY` (`$F583..$F5BC`, 58 bytes posicionados na folga existente de
    `125 B` do `ALIGN 256` após `zoneTbl` e antes de `ProcessHitEffects` em `$F600`):
    - Retorna `ball_y` atual (reativo) enquanto `ball_x < 72`.
    - Calcula `dx = max(0, 138 - ball_x)` (clamping seguro para `ball_x >= 138`).
    - Calcula `dy = dx` (`SLOPE_DIAG`, exato `1,00:1`) ou `dy = dx >> 2`
      (`SLOPE_FLAT`, exato `0,25:1`, duas instruções `LSR`).
    - Projeta verticalmente conforme `ball_dy` com reflexão espelhada única
      exata em `BALL_Y_MIN` (`0`) e `BALL_Y_MAX` (`183`), usando a identidade
      módulo 256 `(s EOR #$FF) + 111` para reflexões na parede inferior
      (cobrindo `184..255` e `256..321`).
    - Preserva `X` (`P1_CENTER`) e `evRow` (passo do paddle da Rodada 17); usa
      zero RAM adicional (`A`, `Y` e o `tempSwap` já existente).
- `tests/test_ai_prediction.py`: 13 testes automatizados sobre a ROM real
  montada cobrindo matemática direta de `PredictBallY` (diagonal cima/baixo,
  `SLOPE_FLAT`, reflexões superior e inferior, overflow/underflow e `ball_x >=
  138`, preservação de registradores, transição exata em `X = 72`, grade
  exaustiva de 560 pontos com ciclos `<= 60`), transição reativo -> preditivo em
  quadros reais, retorno ao centro em `DIR_LEFT`, intervalo de reação de 4
  frames, velocidade `1,5` sl/f preservada, ausência de disparos da IA,
  compatibilidade com DUEL e SCORE, comparação com os cenários da Rodada 18A na
  ROM real (separando bolas fisicamente alcançáveis das impossíveis) e estresse
  de 262 scanlines em 1P e 2P.
- `docs/en/ai-interception-study.md` e `docs/pt-BR/estudo-ia-interceptacao.md`:
  estudo técnico da Rodada 18A integrado junto à implementação da Rodada 18B.

## Alterado

- `src/main.asm` (`UpdateAI`):
  - Substituído `LDA ball_y` em `.targetBall` por `JSR PredictBallY` (chamada
    apenas em quadros de decisão da IA 1P quando `ball_dx == DIR_RIGHT`).
  - Mantidos inalterados o intervalo de reação de 4 frames (`AI_REACTION_MASK =
    %11`), `AI_DEADZONE = 2`, `AI_PADDLE_CENTER_OFFSET = 8`, velocidade
    compartilhada de `1,5` sl/f, retorno ao centro em `DIR_LEFT` e supressão de
    disparos.
- `tests/test_rom.py`: adicionado `PredictBallY` à validação de símbolos obrigatórios.
- `tests/test_ai.py` e `tests/test_paddle_speed.py`: atualizados 3 testes
  legados de clamping de borda da IA (`test_ai_respects_upper_boundary`,
  `test_ai_respects_lower_boundary` e
  `test_ai_clamps_safely_at_both_arena_edges_with_step_2`) que colocavam uma
  bola sintética com `ball_dy = 0` em `x = 80..100` (o que, sob a previsão
  geométrica da Rodada 18B, prevê reflexão de volta ao interior da arena) para
  usar trajetórias válidas chegando exatamente em `y = 0` e `y = 183` em `x = 138`.
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`,
  `docs/benchmarks/latest.md` e `docs/benchmarks/history.csv` atualizados.

## Raciocínio Técnico

### Geometria Fechada Exata no 6502 Sem Multiplicação ou Divisão

Sob a física da bola das Rodadas 15/16B, `|Δy / Δx|` é invariante nas cinco
faixas de velocidade (`1,00..2,00 px/frame`): exato `1,00` em `SLOPE_DIAG` e
`0,25` (`>> 2`) em `SLOPE_FLAT`. Como `dx <= 118 < BALL_Y_MAX (183)`, no máximo
uma reflexão na parede pode ocorrer antes de `x = 138`. Assim, a previsão
geométrica dispensa multiplicações, divisões, tabelas de consulta e RAM extra.

### Por Que o Limiar `AI_PREDICT_X_MIN = 72` Evita Invencibilidade

Os experimentos da Rodada 18A mostraram que prever desde `x = 20` defendia
`99,6%` das bolas possíveis e zerava vitórias humanas (`0/36 = 0,0%`) em
rallies longos. Manter leitura reativa enquanto `ball_x < 72` e ativar a
previsão geométrica a partir de `ball_x >= 72` equilibra defesa e desafio:

| Métrica | Antes (Rodada 17 reativa) | Estudo 18A (`x>=72`) | Depois (Rodada 18B ROM real) |
| --- | ---: | ---: | ---: |
| Diagonais rápidas (`hits=9,12`) fisicamente possíveis defendidas | `28/103` (`27,2%`) | `75/103` (`72,8%`) | **`34/47` (`72,3%`)** (`13` impossíveis) |
| Diagonais rápidas com reflexão defendidas | `77,7%` (todas faixas) | `94,1%` (todas faixas) | **`26/31` (`83,9%`)** (só `hits=9,12`) |
| Vitórias de P0 em 36 rallies simulados | `30/36` (`83,3%`, méd `9,5` hits) | `19/36` (`52,8%`, méd `10,4` hits) | idêntico ao modelo `geo_x72_track` |

### Zero Impacto em ROM, RAM e VBLANK 2P

Posicionar `PredictBallY` (`58 B`) na folga de `ALIGN 256` em `$F583..$F5FF`
deixa ainda `67 B` livres antes de `ProcessHitEffects` (`$F600`), mantendo a
ROM em `2576 / 4096 B` (`+0 B`) com todos os branches na página `$F5xx` (zero
page crossings). Em 2P, `UpdateAI` nunca executa (`4566` ciclos, margem `+298`
inalterada). Em 1P (`M1` sempre inativo), `PredictBallY` custa `17` ciclos
(reativo) ou `49..60` ciclos (preditivo, pior caso em reflexão inferior
`SLOPE_FLAT`) a cada 4 frames, restando **`~947–1055` ciclos** de margem no
VBLANK 1P.

## Impacto de Timing

Antes (Rodada 17, `0ab0700`):
- Scanlines por quadro: `262 / 262`
- Kernel pior caso / folga: `54 / 76` ciclos (`22` folga)
- Trabalho VBLANK (menu): `2420` ciclos
- Trabalho VBLANK 2P pior (`2p_high_x_2missiles`): `4566` ciclos (margem `+298`)
- Trabalho VBLANK 1P decisão IA (M0 voando, P0 mov.): `~3873` ciclos (margem `~991`)
- Loop de Overscan / pior pré-loop: `4` / `439` ciclos

Depois (Rodada 18B):
- Scanlines por quadro: **`262 / 262`** (inalterado)
- Kernel pior caso / folga: **`54 / 76` ciclos (`22` folga)** (inalterado)
- Trabalho VBLANK (menu): **`2420` ciclos** (inalterado)
- Trabalho VBLANK 2P pior (`2p_high_x_2missiles`): **`4566` ciclos (margem `+298`, inalterado)**
- Trabalho VBLANK 1P decisão IA (M0 voando, P0 mov., preditivo): **`~3809..3917` ciclos (margem `+947..+1055`)**
- Loop de Overscan / pior pré-loop: **`4` / `439` ciclos** (inalterado)

## Impacto de Memória

Antes:
- ROM usada: `2576 / 4096` bytes (`1520` livres, `62,9%`)
- RAM usada: `97 / 128` bytes (`31` livres em hardware, `15` abaixo do teto de `112` bytes)

Depois:
- ROM usada: **`2576 / 4096` bytes (`+0` bytes; `PredictBallY` de 58 B absorvida na folga `$F583` do `ALIGN 256`)**
- RAM usada: **`97 / 128` bytes (`+0` bytes; reutiliza `A`, `Y` e `tempSwap`)**

## Testes

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes de ROM).
- `python tools/test.py`: **384 testes executados, 0 falhas, 5 ignorados** (mocks POSIX no Windows), incluindo 13 novos testes em `tests/test_ai_prediction.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Limitações Conhecidas e Roteiro de Validação Manual no Stella

- **Validação interativa na GUI do Stella pendente (não executada em CLI headless):**
  1. Abrir `stella build/wizard-duel.bin` com overlay de scanlines (`Alt+L`) e
     confirmar `262 (NTSC)` fixas em menu, 1P, 2P, DUEL e SCORE.
  2. Alternar `COLOR/BW` para **1P (B/W)** em `MODE_SCORE` e levar rallies até
     velocidade alta (`6+` rebatidas): disparar diagonais rápidas nas paredes
     superior e inferior e confirmar que P1 agora antecipa o ponto pós-quique em
     vez de correr na direção da parede.
  3. Testar vencer a IA 1P alternando cantos opostos, tabelas curtas antes do
     meio da arena (`ball_x < 72`) e bolas rápidas: confirmar que a IA está
     visivelmente mais competente sem virar uma parede imbatível.
  4. Verificar que P1 retorna ao centro quando a bola vai para a esquerda, nunca
     dispara mísseis e mantém exatamente a mesma velocidade (`1,5` sl/f) de P0.
  5. Alternar `COLOR/BW` para **2P (`COLOR`)** e confirmar controles humanos,
     mísseis e `262` scanlines totalmente preservados.
