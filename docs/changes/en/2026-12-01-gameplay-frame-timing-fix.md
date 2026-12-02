# Change: Gameplay Frame Timing Fix & Benchmark Strengthening (Round 16A)

## Objective

Reproduce and fix a pre-existing VBLANK timing overrun in active gameplay
(`STATE_PLAYING`) that slipped frames from 262 to 263 scanlines (`19988`
cycles) under simultaneous 2P movement and active/spawning missiles, and
strengthen `tools/benchmark.py` and `tools/regression.py` so benchmarks report
menu and gameplay VBLANK costs separately instead of masking gameplay behind
`STATE_MENU`.

## Added

- Table-driven event emission in `src/main.asm` (`BuildEvents`):
  - `emitRegTbl` (10 bytes), `emitValTbl` (10 bytes), `emitBitTbl` (10 bytes),
    and `times5Tbl` (10 bytes: `0, 5, ..., 45`), kept on a single page (`$F711-$F738`).
- `tools/emu6502.py`: support for standard 6502 opcodes `LSR A` (`$4A`),
  `EOR abs,X` (`$5D`), `LDA abs,X` (`$BD`), and `LDY abs,X` (`$BC`) with
  accurate page-crossing cycle costs.
- `tools/benchmark.py`: `measure_vblank_profiles()` and `measure_overscan_worst()`,
  reporting `vblank_menu_work`, `vblank_gameplay_work`, `vblank_gameplay_margin`,
  `vblank_worst_scenario`, `gameplay_scanlines`, and `overscan_worst` alongside
  existing metrics.
- `tools/regression.py`: hard checks failing on `vblank_margin < 0` or
  `gameplay_scanlines != 262`, plus visibility of `vblank_work`, `vblank_margin`,
  and `gameplay_scanlines` in comparison tables.
- `tests/test_frame_timing.py`: `TestGameplayFrameTiming` covering menu, DUEL,
  SCORE, 1P AI, 2P simultaneous movement + fire, two active missiles, rebounds,
  goals, KOs, `ResetRally`, varied vertical positions, varied `ball_hits`
  speeds (`0..12`), and worst-case `BuildEvents` clustering / high-X `PosObject`.
- `tests/test_regression.py`: unit tests for invalid `gameplay_scanlines`,
  negative `vblank_margin`, and separate menu vs gameplay benchmark assertions.

## Changed

- `src/main.asm` (`BuildEvents`, `AppendEvent`, `ShiftBy5`, `ConvertDeltas`):
  - Replaced the 10 duplicated `.emitBall`/`.emitM1`/`.emitM0`/`.emitP0`/`.emitP1`
    blocks and linear `CPX` dispatch chain with a single table-driven `.emitObj`
    dispatch (`X = 0..9`), eliminating redundant `evCnt` re-reads and
    `y + HEIGHT` recomputations on OFF events.
  - Changed OFF branches in `.scanP0`..`.scanM1` to fall through directly into
    `CMP evRow`, removing 5 unconditional `JMP`s per scan pass.
  - Replaced per-call `5 * (tblLen - 1) + 5` arithmetic in `AppendEvent` and
    `ShiftBy5` with `times5Tbl` lookups.
  - Deferred clearing the marker's 4 trailing bytes (`evTbl+1..4,Y`) from every
    `.writeEntry` call to a single pass at the end of `ConvertDeltas`.
- `docs/benchmarks/latest.md` and `docs/benchmarks/history.csv` refreshed via
  `python tools/benchmark.py`.
- `docs/en/benchmarks.md`, `docs/pt-BR/benchmarks.md`, `docs/en/timing.md`, and
  `docs/pt-BR/timing.md` updated.

## Technical Reasoning

### Root Cause & Reproduction

With `VBLANK_TIMER_VALUE = 77` (`77 * 64 = 4928` cycles), `INTIM` reaches `0` at
~`4864` cycles, and `WaitVBlank`'s `STA WSYNC` must execute within `4925`
cycles after `STA TIM64T` to land on `S + 65 * 76 = S + 4940` rather than
stalling to `S + 5016` (`263` scanlines).

In active 2P gameplay with both missiles active, `HandleInput` + `UpdatePlayers`
+ `UpdateBall` + `UpdateMissiles` + 5 `PosObject` calls (`PositionPlayers`,
`PositionBall`, `PositionMissiles`) consume `1056..1076` cycles (`~14` scanlines)
before `BuildEvents` begins, leaving at most `3869` cycles for `BuildEvents`.

Reproduced before the fix on `emu6502.py`:
- `STATE_MENU`: `vblank_work = 2616` cycles (`19912` = `262` scanlines).
- `PLAYING 2P move + 2M flying` (`P0Y=81, P1Y=82, m0_y=88, m1_y=89, ball_y=91`):
  `preBE = 1056`, `BuildEvents = 3885`, `vblank_work = 4941` (`rem = 0`) ->
  **`19988` cycles (263 scanlines)**.
- `PLAYING 2P move + fire spawn`: `preBE = 1066`, `BuildEvents = 3885`,
  `vblank_work = 4951` (`rem = 0`) -> **`19988` cycles (263 scanlines)**.
- Adversarial `BuildEvents` clustering sweep `(0, 5, 3, bx=5, m0=1, m1=1)`:
  `BuildEvents = 4004` cycles alone.

### Why Optimize `BuildEvents` Instead of Touching Kernel or Timers

Shrinking the kernel or changing `VBLANK_TIMER_VALUE` was unnecessary and
risky. `BuildEvents` produces the exact same `evTbl`, `nullDelta`, and `tblLen`
outputs while cutting ~`349–370` cycles (and shrinking ROM by 256 bytes, moving
`fineAdjustBegin` from `$FA00` to `$F900`). After the fix:
- `BuildEvents` worst case dropped `4004 -> 3655` cycles.
- `PLAYING 2P move + fire spawn` dropped `4951 -> 4581` cycles (`262.00` lines).
- `PLAYING 2P move + 2M flying` dropped `4941 -> 4571` cycles (`262.00` lines).
- Worst benchmarked gameplay scenario (`2p_high_x_2missiles`): `4566` cycles,
  leaving `+298` cycles of effective margin before `TIM64T` expiry.

## Timing Impact

Before:
- Frame scanlines: `262` in menu, **`263` (`19988` cycles)** in `2P move + fire` / `2P move + 2M flying`
- VBLANK reported (menu): `2620` cycles (`margin = 2244`)
- VBLANK gameplay worst observed: `4951+` cycles (`BuildEvents` up to `4004`)
- Kernel worst case: `54 / 76` cycles (slack `22`)
- Overscan loop: `5` (worst pre-loop `360` cycles)

After:
- Frame scanlines: **`262` (`19912` cycles)** across all menu and gameplay scenarios
- VBLANK menu work: `2420` cycles
- VBLANK gameplay worst work: `4566` cycles (`2p_high_x_2missiles`, `BuildEvents` max `3655`)
- VBLANK effective margin: **`+298` cycles**
- Kernel worst case: `54 / 76` cycles (unchanged)
- Overscan loop: `5` (worst pre-loop `360` cycles, unchanged)

## Memory Impact

Before:
- ROM used: `2576 / 4096` bytes (`1520` available)
- RAM used: `95 / 128` bytes (`33` available)

After:
- ROM used: **`2320 / 4096` bytes (`-256` bytes, `1776` available)**
- RAM used: `95 / 128` bytes (unchanged)

## Tests

- `python tools/build.py --clean`: PASS (`2320` bytes ROM).
- `python tools/test.py`: **347 tests ran, 0 failures, 5 skipped** (POSIX-only mocks on Windows).
- `python tools/benchmark.py`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`).
- `python tools/regression.py`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Known Limitations & Stella Visual Validation Checklist

- **Stella GUI visual validation not run in headless CLI session:** automated
  checks verified `emu6502.py` cycle counts and `stella -rominfo`, but interactive
  GUI playback in Stella must be confirmed visually using this checklist:
  1. Launch `stella build/wizard-duel.bin` and open the debugger (`~`) or scanline
     overlay (`Alt+L`).
  2. Verify `Scanlines: 262 (NTSC)` on the mode selection screen (`STATE_MENU`).
  3. Press `RESET` to enter `MODE_DUEL` (red P0) and verify `262` scanlines while
     moving both P0 and P1 continuously up/down and firing both missiles rapidly.
  4. Move the ball near P0/P1 (`P0Y ~ 81`, `P1Y ~ 82`, `ball_y ~ 90`) with both
     missiles active and confirm zero vertical screen shake or scanline count jump.
  5. Toggle `SELECT` -> `MODE_SCORE` and `COLOR/BW` -> 1P AI; confirm `262`
     scanlines across rebounds, goals, KOs, and rally resets.
