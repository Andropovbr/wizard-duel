# Mudança: Correção de Timing em Gameplay e Fortalecimento dos Benchmarks (Rodada 16A)

## Objetivo

Reproduzir e corrigir um estouro preexistente de timing no VBLANK em gameplay
ativo (`STATE_PLAYING`) que fazia quadros derraparem de 262 para 263 scanlines
(`19988` ciclos) sob movimentação simultânea de 2 jogadores com mísseis ativos
ou disparados, além de fortalecer `tools/benchmark.py` e `tools/regression.py`
para medir e reportar menu e gameplay separadamente.

## Adicionado

- Emissão orientada a tabelas em `src/main.asm` (`BuildEvents`):
  - `emitRegTbl` (10 bytes), `emitValTbl` (10 bytes), `emitBitTbl` (10 bytes) e
    `times5Tbl` (10 bytes: `0, 5, ..., 45`), mantidos na mesma página (`$F711-$F738`).
- `tools/emu6502.py`: suporte aos opcodes padrão 6502 `LSR A` (`$4A`),
  `EOR abs,X` (`$5D`), `LDA abs,X` (`$BD`) e `LDY abs,X` (`$BC`), com
  contabilização exata de ciclo extra em cruzamento de página.
- `tools/benchmark.py`: `measure_vblank_profiles()` e `measure_overscan_worst()`,
  reportando `vblank_menu_work`, `vblank_gameplay_work`, `vblank_gameplay_margin`,
  `vblank_worst_scenario`, `gameplay_scanlines` e `overscan_worst` junto às
  métricas existentes.
- `tools/regression.py`: verificações rígidas falhando em `vblank_margin < 0` ou
  `gameplay_scanlines != 262`, além da exibição de `vblank_work`, `vblank_margin`
  e `gameplay_scanlines` na tabela comparativa.
- `tests/test_frame_timing.py`: classe `TestGameplayFrameTiming` cobrindo menu,
  DUEL, SCORE, 1P IA, movimentação + disparo simultâneos 2P, dois mísseis
  ativos, rebatidas, gols, KOs, `ResetRally`, posições verticais variadas,
  velocidades `ball_hits` (`0..12`) e estresse de empilhamento em `BuildEvents`
  / X alto em `PosObject`.
- `tests/test_regression.py`: testes unitários para `gameplay_scanlines`
  inválido, `vblank_margin` negativo e métricas separadas de menu vs gameplay.

## Alterado

- `src/main.asm` (`BuildEvents`, `AppendEvent`, `ShiftBy5`, `ConvertDeltas`):
  - Substituídos os 10 blocos duplicados `.emitBall`/`.emitM1`/`.emitM0`/`.emitP0`/`.emitP1`
    e a cadeia linear de `CPX` por um único despacho em tabela `.emitObj`
    (`X = 0..9`), eliminando releituras redundantes de `evCnt` e recálculos de
    `y + HEIGHT` nos eventos OFF.
  - Os desvios OFF em `.scanP0`..`.scanM1` passaram a cair diretamente em
    `CMP evRow`, removendo 5 `JMP`s incondicionais por iteração.
  - Substituída a multiplicação repetida `5 * (tblLen - 1) + 5` em `AppendEvent`
    e `ShiftBy5` por leitura em `times5Tbl`.
  - Adiada a zeragem dos 4 bytes finais do marcador (`evTbl+1..4,Y`) de cada
    `.writeEntry` para uma única passagem ao final de `ConvertDeltas`.
- `docs/benchmarks/latest.md` e `docs/benchmarks/history.csv` atualizados via
  `python tools/benchmark.py`.
- `docs/en/benchmarks.md`, `docs/pt-BR/benchmarks.md`, `docs/en/timing.md` e
  `docs/pt-BR/timing.md` atualizados.

## Raciocínio Técnico

### Causa Raiz e Reprodução

Com `VBLANK_TIMER_VALUE = 77` (`77 * 64 = 4928` ciclos), `INTIM` atinge `0` em
~`4864` ciclos, e o `STA WSYNC` de `WaitVBlank` precisa executar até `4925`
ciclos após `STA TIM64T` para alinhar em `S + 65 * 76 = S + 4940` em vez de
pular para `S + 5016` (`263` scanlines).

Em gameplay 2P com os dois mísseis ativos, `HandleInput` + `UpdatePlayers` +
`UpdateBall` + `UpdateMissiles` + 5 chamadas a `PosObject` (`PositionPlayers`,
`PositionBall`, `PositionMissiles`) consomem `1056..1076` ciclos (`~14` scanlines)
antes de `BuildEvents` iniciar, restando no máximo `3869` ciclos para `BuildEvents`.

Reproduzido antes da correção no `emu6502.py`:
- `STATE_MENU`: `vblank_work = 2616` ciclos (`19912` = `262` scanlines).
- `PLAYING 2P move + 2M flying` (`P0Y=81, P1Y=82, m0_y=88, m1_y=89, ball_y=91`):
  `preBE = 1056`, `BuildEvents = 3885`, `vblank_work = 4941` (`rem = 0`) ->
  **`19988` ciclos (263 scanlines)**.
- `PLAYING 2P move + fire spawn`: `preBE = 1066`, `BuildEvents = 3885`,
  `vblank_work = 4951` (`rem = 0`) -> **`19988` ciclos (263 scanlines)**.
- Varredura adversarial de empilhamento no `BuildEvents` `(0, 5, 3, bx=5, m0=1, m1=1)`:
  `BuildEvents = 4004` ciclos isoladamente.

### Por que Otimizar `BuildEvents` em vez de Alterar Kernel ou Timers

Encolher o kernel ou alterar `VBLANK_TIMER_VALUE` era desnecessário e arriscado.
A otimização em `BuildEvents` gera exatamente os mesmos bytes em `evTbl`,
`nullDelta` e `tblLen`, recuperando ~`349–370` ciclos e reduzindo a ROM em 256
bytes (`fineAdjustBegin` moveu de `$FA00` para `$F900`). Após a correção:
- Pior caso do `BuildEvents` caiu `4004 -> 3655` ciclos.
- `PLAYING 2P move + fire spawn` caiu `4951 -> 4581` ciclos (`262.00` linhas).
- `PLAYING 2P move + 2M flying` caiu `4941 -> 4571` ciclos (`262.00` linhas).
- Pior cenário medido no benchmark (`2p_high_x_2missiles`): `4566` ciclos, com
  margem efetiva de **`+298` ciclos** antes da expiração do `TIM64T`.

## Impacto de Timing

Antes:
- Scanlines do quadro: `262` no menu, **`263` (`19988` ciclos)** em `2P move + fire` / `2P move + 2M flying`
- VBLANK reportado (menu): `2620` ciclos (`margin = 2244`)
- Pior VBLANK observado em gameplay: `4951+` ciclos (`BuildEvents` até `4004`)
- Pior caso do kernel: `54 / 76` ciclos (folga `22`)
- Loop do overscan: `5` (pior pré-loop `360` ciclos)

Depois:
- Scanlines do quadro: **`262` (`19912` ciclos)** em todos os cenários de menu e gameplay
- Trabalho VBLANK em menu: `2420` ciclos
- Pior trabalho VBLANK em gameplay: `4566` ciclos (`2p_high_x_2missiles`, `BuildEvents` máx `3655`)
- Margem efetiva de VBLANK: **`+298` ciclos**
- Pior caso do kernel: `54 / 76` ciclos (inalterado)
- Loop do overscan: `5` (pior pré-loop `360` ciclos, inalterado)

## Impacto de Memória

Antes:
- ROM usada: `2576 / 4096` bytes (`1520` disponíveis)
- RAM usada: `95 / 128` bytes (`33` disponíveis)

Depois:
- ROM usada: **`2320 / 4096` bytes (`-256` bytes, `1776` disponíveis)**
- RAM usada: `95 / 128` bytes (inalterado)

## Testes

- `python tools/build.py --clean`: PASS (`2320` bytes de ROM).
- `python tools/test.py`: **347 testes executados, 0 falhas, 5 pulados** (mocks POSIX no Windows).
- `python tools/benchmark.py`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`).
- `python tools/regression.py`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Limitações Conhecidas e Roteiro de Validação Visual no Stella

- **Validação visual interativa no Stella não executada nesta sessão CLI:** as
  checagens automatizadas validaram os ciclos via `emu6502.py` e os metadados
  via `stella -rominfo`; a inspeção visual na GUI do Stella deve seguir este roteiro:
  1. Abrir `stella build/wizard-duel.bin` e ativar o contador de scanlines
     (`Alt+L`) ou o debugger (`~`).
  2. Confirmar `Scanlines: 262 (NTSC)` na tela de seleção (`STATE_MENU`).
  3. Pressionar `RESET` para entrar em `MODE_DUEL` (P0 vermelho) e verificar
     `262` scanlines estáveis movimentando P0 e P1 continuamente e disparando
     ambos os mísseis em sequência rápida.
  4. Aproximar a bola dos paddles (`P0Y ~ 81`, `P1Y ~ 82`, `ball_y ~ 90`) com os
     dois mísseis ativos e confirmar ausência de tremor vertical ou salto de scanline.
  5. Alternar `SELECT` -> `MODE_SCORE` e `COLOR/BW` -> 1P IA; confirmar `262`
     scanlines em rebatidas, gols, KOs e resets de rally.
