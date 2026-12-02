# Change: AI Geometric Interception Prediction (Round 18B)

## Objective

Implement the distance-gated geometric interception predictor recommended in the
Round 18A technical study (`docs/en/ai-interception-study.md`) so the 1P AI
(P1) anticipates ball arrival and wall reflections against fast diagonal
trajectories while keeping the AI beatable by skillful aiming, with zero extra
RAM, zero ROM growth, and zero VBLANK/Overscan/Kernel timing regressions.

## Added

- `src/constants.inc`:
  - `AI_P1_INTERCEPT_X = PLAYER2_X + 2` (`138`, leftmost lit contact pixel of P1's `PADDLE_BITS`).
  - `AI_PREDICT_X_MIN = 72` (horizontal threshold where geometric prediction activates).
- `src/main.asm`:
  - `PredictBallY` (`$F583..$F5BC`, 58 bytes placed in the existing `125 B`
    `ALIGN 256` slack after `zoneTbl` and before `ProcessHitEffects` at `$F600`):
    - Returns current `ball_y` (reactive) when `ball_x < 72`.
    - Computes `dx = max(0, 138 - ball_x)` (safe clamping for `ball_x >= 138`).
    - Computes `dy = dx` (`SLOPE_DIAG`, exact `1.00:1`) or `dy = dx >> 2`
      (`SLOPE_FLAT`, exact `0.25:1`, two `LSR` instructions).
    - Projects vertically along `ball_dy` with exact single-bounce mirror
      reflection off `BALL_Y_MIN` (`0`) and `BALL_Y_MAX` (`183`), using the
      mod-256 identity `(s EOR #$FF) + 111` for downward wall bounces
      (covering both `184..255` and `256..321`).
    - Preserves `X` (`P1_CENTER`) and `evRow` (Round 17 paddle step); uses zero
      additional RAM (`A`, `Y`, and existing `tempSwap`).
- `tests/test_ai_prediction.py`: 13 automated tests over the real assembled ROM
  covering direct `PredictBallY` math (diagonal UP/DOWN, `SLOPE_FLAT`, top &
  bottom wall reflections, overflow/underflow & `ball_x >= 138`, register
  preservation, exact transition at `X = 72`, exhaustive 560-point grid with
  bounded cycles `<= 60`), live-frame reactive-vs-predictive switch, return to
  center on `DIR_LEFT`, 4-frame reaction delay, `1.5` sl/f speed parity, zero
  AI firing, DUEL & SCORE compatibility, Round 18A real-ROM fast-diagonal
  comparison (separating physically reachable vs impossible shots), and
  262-scanline stress across 1P and 2P.
- `docs/en/ai-interception-study.md` and `docs/pt-BR/estudo-ia-interceptacao.md`:
  Round 18A technical study committed alongside the Round 18B implementation.

## Changed

- `src/main.asm` (`UpdateAI`):
  - Replaced `LDA ball_y` at `.targetBall` with `JSR PredictBallY` (only called
    on 1P AI decision frames when `ball_dx == DIR_RIGHT`).
  - Kept 4-frame reaction delay (`AI_REACTION_MASK = %11`), `AI_DEADZONE = 2`,
    `AI_PADDLE_CENTER_OFFSET = 8`, `1.5` sl/f shared speed, return-to-center on
    `DIR_LEFT`, and fire suppression completely unchanged.
- `tests/test_rom.py`: added `PredictBallY` to required symbol validation.
- `tests/test_ai.py` and `tests/test_paddle_speed.py`: updated 3 legacy
  AI boundary-clamp tests (`test_ai_respects_upper_boundary`,
  `test_ai_respects_lower_boundary`, and
  `test_ai_clamps_safely_at_both_arena_edges_with_step_2`) that previously
  placed a synthetic `ball_dy = 0` ball at `x = 80..100` (which under Round 18B
  geometric prediction reflects off the wall back toward mid-arena) to launch
  valid trajectories arriving at `y = 0` and `y = 183` at `x = 138`.
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`,
  `docs/benchmarks/latest.md`, and `docs/benchmarks/history.csv` updated.

## Technical Reasoning

### Exact Closed-Form 6502 Geometry Without Multiplication or Division

Under Round 15/16B ball physics, `|Δy / Δx|` is invariant across all five
progressive speed tiers (`1.00..2.00 px/frame`): exactly `1.00` for `SLOPE_DIAG`
and `0.25` (`>> 2`) for `SLOPE_FLAT`. Because `dx <= 118 < BALL_Y_MAX (183)`,
at most one wall bounce can occur before arrival at `x = 138`. Thus closed-form
interception prediction needs zero multiplications, zero divisions, zero lookup
tables, and zero extra RAM.

### Why Distance-Gating at `AI_PREDICT_X_MIN = 72` Prevents Invincibility

Round 18A experiments demonstrated that full-court prediction from `x = 20`
yielded `99.6%` saves on physically reachable shots and **`0/36` (`0.0%`)**
human wins in long aiming rallies — effectively an unbeatable wall. Keeping
reactive tracking while `ball_x < 72` and activating geometric prediction once
`ball_x >= 72` delivers balanced, organic defense:

| Metric | Before (Round 17 reactive) | Round 18A study (`x>=72`) | After (Round 18B real ROM) |
| --- | ---: | ---: | ---: |
| Fast diagonals (`hits=9,12`) physically possible saved | `28/103` (`27.2%`) | `75/103` (`72.8%`) | **`34/47` (`72.3%`)** (13 imposs.) |
| Fast diagonals with wall bounce saved | `77.7%` (all tiers) | `94.1%` (all tiers) | **`26/31` (`83.9%`)** (fast `9,12` only) |
| 36-rally P0 wins vs aiming human (study simulation) | `30/36` (`83.3%`, avg `9.5` hits) | `19/36` (`52.8%`, avg `10.4` hits) | matches `geo_x72_track` (exact formula) |

### Zero ROM / RAM / 2P VBLANK Impact

Placing `PredictBallY` (`58 B`) inside the `$F583..$F5FF` `ALIGN 256` slack
leaves `67 B` free before `ProcessHitEffects` (`$F600`), so total ROM stays at
`2576 / 4096 B` (`+0 B`) and all internal branches reside in page `$F5xx` (zero
page crossings). In 2P mode `UpdateAI` never runs (`4566` cycles, `+298` margin
untouched). In 1P mode (`M1` permanently inactive), `PredictBallY` costs `17`
cycles (reactive) or `49..60` cycles (predictive, worst case `SLOPE_FLAT`
bottom bounce) once every 4 frames, leaving **`~947–1055` cycles** of 1P VBLANK
margin.

## Timing Impact

Before (Round 17, `0ab0700`):
- Frame scanlines: `262 / 262`
- Kernel worst / slack: `54 / 76` cycles (`22` slack)
- VBLANK menu work: `2420` cycles
- VBLANK 2P worst (`2p_high_x_2missiles`): `4566` cycles (margin `+298`)
- VBLANK 1P AI decision (M0 flying, P0 move): `~3873` cycles (margin `~991`)
- Overscan loop / worst pre-loop: `4` / `439` cycles

After (Round 18B):
- Frame scanlines: **`262 / 262`** (unchanged)
- Kernel worst / slack: **`54 / 76` cycles (`22` slack)** (unchanged)
- VBLANK menu work: **`2420` cycles** (unchanged)
- VBLANK 2P worst (`2p_high_x_2missiles`): **`4566` cycles (margin `+298`, unchanged)**
- VBLANK 1P AI decision (M0 flying, P0 move, predictive): **`~3809..3917` cycles (margin `+947..+1055`)**
- Overscan loop / worst pre-loop: **`4` / `439` cycles** (unchanged)

## Memory Impact

Before:
- ROM used: `2576 / 4096` bytes (`1520` available, `62.9%`)
- RAM used: `97 / 128` bytes (`31` available HW, `15` below `112`-byte budget)

After:
- ROM used: **`2576 / 4096` bytes (`+0` bytes; `PredictBallY` 58 B absorbed in `$F583` `ALIGN 256` slack)**
- RAM used: **`97 / 128` bytes (`+0` bytes; reuses `A`, `Y`, and `tempSwap`)**

## Tests

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes ROM).
- `python tools/test.py`: **384 tests ran, 0 failures, 5 skipped** (POSIX-only mocks on Windows), including 13 new tests in `tests/test_ai_prediction.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Known Limitations & Stella Manual Validation Checklist

- **Interactive Stella GUI validation pending (not executed in headless CLI):**
  1. Launch `stella build/wizard-duel.bin` with scanline overlay (`Alt+L`) and
     confirm steady `262 (NTSC)` across menu, 1P, 2P, DUEL, and SCORE.
  2. Switch `COLOR/BW` to **1P (B/W)** in `MODE_SCORE` and play rallies into
     high speed (`6+` rebounds): send fast diagonal shots toward the top and
     bottom walls and confirm P1 now anticipates post-bounce arrival instead of
     chasing into the wall.
  3. Test beating the 1P AI with sharp corner mix-ups, wall bounces near P0's
     side (`ball_x < 72`), and high-speed opposite-corner shots: confirm the AI
     is noticeably tougher yet genuinely beatable without feeling robotic.
  4. Verify P1 returns smoothly to center when the ball moves left, never fires
     missiles, and moves at the exact same `1.5` sl/f speed as P0.
  5. Switch `COLOR/BW` to **2P (`COLOR`)** and confirm human controls, missiles,
     and `262` scanlines are completely unaffected.
