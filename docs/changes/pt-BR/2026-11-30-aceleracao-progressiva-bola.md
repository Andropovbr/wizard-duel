# Mudança: Aceleração Progressiva da Bola (Rodada 15)

## Objetivo

Implementar aceleração horizontal progressiva e determinística da bola de acordo
com as rebatidas válidas acumuladas nos paddles durante um rally, tornando as
trocas gradualmente mais rápidas e permitindo vencer a IA defensiva 1P com
habilidade, sem alterar o display kernel, a IA, os disparos ou o HUD.

## Adicionado

- Constante `BALL_HITS_MAX = 12` em `constants.inc`
- Variáveis de RAM no segmento `VARS` de `main.asm`:
  - `ball_hits DS 1` (rebatidas válidas acumuladas no rally, 0..12)
  - `ball_subx DS 1` (acumulador fracionário subpixel de 8 bits, 0..255)
- Tabela `ballFracTbl` em `main.asm`: tabela de 13 bytes mapeando `ball_hits`
  para incrementos de 1/256 px por frame (`$00`, `$40`, `$80`, `$C0`) ou
  sentinela `$FF` na velocidade máxima:
  - `0..2` rebatidas: `+$00/frame` -> `1,00 px/frame` (`[1, 1, 1, 1]`)
  - `3..5` rebatidas: `+$40/frame` -> `1,25 px/frame` (`[1, 1, 1, 2]`)
  - `6..8` rebatidas: `+$80/frame` -> `1,50 px/frame` (`[1, 2, 1, 2]`)
  - `9..11` rebatidas: `+$C0/frame` -> `1,75 px/frame` (`[1, 2, 2, 2]`)
  - `12+` rebatidas: sentinela `$FF` -> `2,00 px/frame` (`[2, 2, 2, 2]`)
- Tabela `reboundIncTbl` em `main.asm`: tabela paralela de 8 bytes junto a
  `reboundTbl` que retorna `1` somente quando o contato no paddle inverte
  `ball_dx`, e `0` nos demais casos.
- Suíte `tests/test_ball_speed.py` (17 testes unitários e simulações completas de
  múltiplos rallies cobrindo todos os 18 requisitos).

## Alterado

- `UpdateBall` (`src/main.asm`):
  - Calcula passo horizontal de 1 ou 2 px via Carry a partir de
    `ballFracTbl[ball_hits] + ball_subx` (ou Carry=1 direto em `ball_hits == 12`).
  - Aplica clamping rigoroso em `[BALL_X_MIN, BALL_X_MAX]` (`[0, 159]`) para que
    um passo de 2 px próximo à borda nunca ultrapasse 159 nem sofra underflow
    abaixo de 0, preservando rebotes no DUEL, detecção de gol no SCORE e a
    validade de `PositionBall`.
  - Velocidade vertical permanece inalterada (1 scanline/frame).
- `ApplyBallRebound` (`src/main.asm`):
  - Soma `reboundIncTbl,Y` a `ball_hits` com teto em `BALL_HITS_MAX` (12),
    contabilizando exclusivamente contatos que invertem `ball_dx` (ignorando
    contatos persistentes em frames consecutivos, contatos pelas costas do
    paddle, paredes superior/inferior, bordas do DUEL e gols/KOs).
- `OverscanWait` (`src/main.asm`):
  - Removidas as 4 instruções `NOP` (8 ciclos) para compensar os +16..18 ciclos
    adicionados em `ApplyBallRebound`, mantendo a primeira escrita `WSYNC` do
    overscan centralizada na janela `(K+304, K+380]`.
- `ResetRally` (`src/main.asm`):
  - Zera `ball_hits` e `ball_subx` em todo reset de rally (gols no SCORE, KOs
    no SCORE e início de partida via `InitGame` em DUEL e SCORE).
- `tests/test_ball.py`: estendido o interpretador `Mini6502` (`TAY`, `LDA abs,Y`,
  `SEC`, `SBC #imm`, `ADC #imm`, `AND #imm`, `BCC`, `BCS`, e correção da flag
  Carry em `cmp_imm`) e atualizada asserção de RAM para 95 bytes.
- `tests/test_memory.py`: atualizada asserção de RAM para 95 bytes (`$80-$DE`).
- `tests/test_rom.py`: adicionados `ball_hits`, `ball_subx`, `ballFracTbl` e
  `reboundIncTbl` à verificação de símbolos.
- `docs/en/architecture.md` e `docs/pt-BR/arquitetura.md`: atualizados com a Rodada 15.

## Raciocínio Técnico

### Por Que `step_x <= 2` Nunca Atravessa os Paddles

Ambos os paddles desenham `PADDLE_BITS = %00111100`, ocupando 4 color clocks de
largura (`18..21` para P0 e `138..141` para P1), enquanto `BALL_WIDTH = 1` pixel.
Mesmo na velocidade máxima de `2 px/frame`, a bola permanece ao menos 2 frames
dentro da faixa horizontal de cada paddle, tornando o tunneling horizontal
matematicamente impossível.

### Acumulador Subpixel via Carry e Margem de VBLANK

Uma primeira abordagem baseada em duas tabelas e um contador de fase de 4
frames (`ballLevelTbl` + `ballStepTbl` + `tempSwap`) adicionou ~78 ciclos em
`UpdateBall`, elevando o pior caso de stress 2P no VBLANK (`p0=82, p1=83, by=90`
com ambos os mísseis ativos em `BuildEvents`) para 5178 ciclos e ultrapassando o
limite do timer `TIM64T = 77` (~5148 ciclos), deslizando para 263 scanlines.
A substituição pelo acumulador subpixel `ball_subx` via Carry (`ADC #1` e
`SBC #1`/`#2` consumindo o Carry diretamente) reduziu o bloco de velocidade e
movimento de `UpdateBall` para ~35–39 ciclos e trouxe o mesmo cenário de stress
para 5102 ciclos, mantendo todos os frames travados em 262 scanlines.

### Contagem de Rebatidas Sem Artefatos dos Latches

Como `ApplyBallRebound` já indexa `reboundTbl` por
`(old_dx_slot * 4 + contact_flags)`, a tabela paralela `reboundIncTbl` retorna
`1` apenas nos casos `(RIGHT, P1)`, `(RIGHT, both)` e `(LEFT, P0)`. Contatos
persistentes em frames subsequentes, nos quais a bola já se afasta (`(LEFT, P1)`
ou `(RIGHT, P0)`), retornam `0`, evitando contagem duplicada. Colisões com
paredes e bordas no DUEL ocorrem em `UpdateBall` e nunca alteram `ball_hits`.

### Alinhamento de Ciclos no Overscan

A adição de 16..18 ciclos em `ApplyBallRebound` (corpo total de 43..45 ciclos)
combinada à remoção dos 8 ciclos de `NOP` em `OverscanWait` posiciona a primeira
escrita `WSYNC` do overscan em `K+320..K+369` em todos os caminhos de DUEL,
SCORE e KO tanto no `emu6502` quanto no 6502 real, mantendo margem >= 11 ciclos
nos dois extremos da janela `(K+304, K+380]`.

## Impacto de Timing

Antes (PR #14):
- Scanlines por frame: 262
- Pior caso do kernel: 54 / 76 ciclos (folga de 22 ciclos)
- Benchmark VBLANK (menu): 2620 ciclos (margem 2244)
- Laço WSYNC Overscan: 5 (primeiro WSYNC em K+313..K+357)

Depois (Rodada 15):
- Scanlines por frame: 262 (inalterado)
- Pior caso do kernel: 54 / 76 ciclos (inalterado)
- Benchmark VBLANK (menu): 2620 ciclos (inalterado; pior caso de stress em `STATE_PLAYING` medido em 5102 ciclos, dentro do limite do VBLANK)
- Laço WSYNC Overscan: 5 (primeiro WSYNC em K+320..K+369 dentro de `(K+304, K+380]`)

## Impacto de Memória

Antes:
- ROM usada: 2576 bytes / 4096 (62,9%)
- RAM usada: 93 bytes / 128 (72,7%)

Depois:
- ROM usada: 2576 bytes / 4096 (62,9%, acomodado no preenchimento de alinhamento antes de `$FA00`)
- RAM usada: 95 bytes / 128 (74,2%, +2 bytes: `ball_hits`, `ball_subx`)
- RAM livre: 33 bytes (17 bytes abaixo do orçamento de 112 bytes do projeto)

## Testes

- Suíte completa (`python tools/test.py`):
  - 17 novos testes em `tests/test_ball_speed.py` cobrindo todos os 18 requisitos
  - 341 testes executados no total, 0 falhas, 5 pulados (mocks POSIX-only no Windows)
  - Quality gates: ROM <= 4096 (PASS), RAM <= 128 (PASS), 262 scanlines (PASS)
- Comparação de regressão (`python tools/regression.py`):
  - Todos os limites rígidos PASS.

## Limitações Conhecidas

- **Aceleração apenas horizontal:** Como `ball_dy` permanece constante em
  1 scanline/frame enquanto a velocidade horizontal dobra para 2,00 px/frame,
  trajetórias em velocidade máxima ficam mais rasas (`dy/dx = 0,5` em vez de
  `1,0`), reduzindo o deslocamento vertical por travessia. Como proposta para
  uma rodada futura, pode-se introduzir aceleração vertical proporcional ou
  ângulos de rebatida por zona do paddle para manter diagonais mais agudas em
  altas velocidades.
- **Sem validação visual executada no Stella GUI:** A fluidez visual no Stella
  deve ser conferida manualmente seguindo o roteiro de validação.
