# Change: Five-Zone Extreme Paddle Rebounds (Round 19B)

## Objective

Implement the five-zone paddle contact system (`3/4/5/4/3`) with `1.5:1` extreme
trajectories (`SLOPE_STEEP = 2`) and updated AI geometric interception
prediction (`PredictBallY`) recommended in the Round 19A study
(`docs/en/extreme-rebounds-study.md`), enabling intentional Pong-style wall-bank
plays while preserving exact 262-scanline stability, the 54/76-cycle visible
kernel, zero RAM growth, and zero ROM growth.

## Added

- `src/constants.inc`:
  - `SLOPE_STEEP = 2` (`1.50:1` vertical-to-horizontal ratio, `1..3` scanlines/frame).
  - `ZONE_EXT_TOP_MAX = 2`, `ZONE_MID_BOT_MAX = 15` (and updated `ZONE_TOP_MAX = 6`,
    `ZONE_CENTER_MAX = 11`).
- `src/main.asm`:
  - `zoneSlopeTbl` (`19` bytes at `$F57F` in page `$F5xx`, mapping `u = 0..18`
    to `SLOPE_STEEP`, `SLOPE_DIAG`, or `SLOPE_FLAT`).
- `tools/benchmark.py`:
  - Added `2p_high_x_steep_2missiles` VBLANK scenario (`ball_slope = SLOPE_STEEP`
    with clustered rows + high-X `PosObject` + 2 active missiles) and updated
    `1p_ai_decision` to exercise `PredictBallY`'s `SLOPE_STEEP` path.
- `tests/test_extreme_rebounds.py`: comprehensive test suite split into
  `TestExtremeReboundPhysics` and `TestExtremeReboundAIAndBalance`, covering all
  17 required verification areas on the assembled ROM.
- `docs/en/extreme-rebounds-study.md` and `docs/pt-BR/estudo-rebatidas-extremas.md`:
  Round 19A technical study committed alongside the implementation.

## Changed

- `src/main.asm`:
  - `ApplyBallRebound` & `zoneTbl`: expanded from 3 zones (`6/7/6`) to 5
    symmetrical zones (`3/4/5/4/3`) using `zoneTbl` + `zoneSlopeTbl` (`+2`
    cycles on valid rebounds -> worst Overscan `K+441 <= K+456`, keeping
    `OVERSCAN_LOOP_COUNT = 4`).
  - `UpdateBall`: kept 100% contiguous (zero helper `JSR`) while generalizing
    vertical movement and mirror wall reflections to `step_y ∈ {1, 2, 3}` via
    VBLANK scratch `tempCount` and `(y_new EOR #$FF) + 111`. For `SLOPE_STEEP`,
    `step_x == 2` sets `step_y = 3` (`CPX #2 -> Carry=1 -> TXA; ADC #0`) and
    `step_x == 1` toggles `ball_suby += $80` to step `1` or `2` (`1 + Carry`),
    achieving an exact, phase-invariant `1.50:1` ratio across all 5 speed tiers.
  - `PredictBallY` (`$F592..$F5DB`, single page `$F5xx`): extended to recognize
    all three slopes (`SLOPE_DIAG -> dx`, `SLOPE_FLAT -> dx >> 2`,
    `SLOPE_STEEP -> dx + (dx >> 1)`), preserving `AI_PREDICT_X_MIN = 72`,
    4-frame reaction cadence, `1.5` sl/f speed, `AI_DEADZONE`, return-to-center,
    and zero AI firing.
- `tests/test_ball.py`, `tests/test_rom.py`, `tests/test_directional_rebound.py`, `tests/test_ai_prediction.py`:
  - Added `TXA` (`$8A`) to `Mini6502`; added `zoneSlopeTbl` to symbol checks;
    updated 5 zone-table assertions in `test_directional_rebound.py` from the
    Round 16B 3-zone boundaries (`0..5`, `6..12`, `13..18`) to the Round 19B
    5-zone boundaries (`0..2`, `3..6`, `7..11`, `12..15`, `16..18`); extended
    `_ref_predict` in `test_ai_prediction.py` to all 3 slopes and updated its
    direct `PredictBallY` cycle bound from `<= 60` (Round 18B 2-slope dispatch)
    to `<= 71` (Round 19B 3-slope dispatch).
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`, `docs/en/timing.md`,
  `docs/pt-BR/timing.md`, `docs/en/backlog.md`, `docs/pt-BR/backlog.md`,
  `docs/benchmarks/latest.md`, and `docs/benchmarks/history.csv` updated.

## Technical Reasoning

### Five-Zone Contact Map (`u = clamp((ball_y + 1) - paddle_y, 0, 18)`)

| Zone | `u` Range | Rows | `ball_dy` | `ball_slope` | Ratio (`|vy/vx|`) |
| --- | --- | ---: | --- | --- | ---: |
| Extreme top | `0..2` | 3 | `DIR_UP` (`$FF`) | `SLOPE_STEEP` (2) | `1.50:1` |
| Intermediate top | `3..6` | 4 | `DIR_UP` (`$FF`) | `SLOPE_DIAG` (0) | `1.00:1` |
| Center | `7..11` | 5 | preserved | `SLOPE_FLAT` (1) | `0.25:1` |
| Intermediate bottom | `12..15` | 4 | `DIR_DOWN` (`$01`) | `SLOPE_DIAG` (0) | `1.00:1` |
| Extreme bottom | `16..18` | 3 | `DIR_DOWN` (`$01`) | `SLOPE_STEEP` (2) | `1.50:1` |

### Phase-Invariant `1.50:1` Fractional Arithmetic Across All 5 Speed Tiers

In every 8-frame period of `ballFracTbl`, the number of `step_x == 1` frames is
always even (`8, 6, 4, 2, 0`) regardless of `ball_subx`'s initial phase
(`$00, $40, $80, $C0`). Thus `ball_suby += $80` completes an exact integer
number of `(1, 2)` pairs in every 8-frame cycle while `step_x == 2` emits exact
`3`-scanline steps:

| Tier (`ball_hits`) | `vx` (px/f) | `SLOPE_STEEP vy` (sl/f) | Verified 24-frame `Δy / Δx` |
| --- | ---: | ---: | ---: |
| `0..2` | `1.00` | `1.500` (`[1,2]`) | `36 / 24 = 1.500000` |
| `3..5` | `1.25` | `1.875` (`1..3`) | `45 / 30 = 1.500000` |
| `6..8` | `1.50` | `2.250` (`1..3`) | `54 / 36 = 1.500000` |
| `9..11` | `1.75` | `2.625` (`1..3`) | `63 / 42 = 1.500000` |
| `12+` | `2.00` | `3.000` (`[3]`) | `72 / 48 = 1.500000` |

### Contiguous `UpdateBall` Fitting Inside the 16-Byte Pre-`$F500` Slack

Replacing the Round 16B `step_y ∈ {1, 2}` special cases in `.moveVertical` with
generalized `ADC tempCount` / `SBC tempCount` and `(A EOR #$FF) + 111` saved
`12` bytes, and computing `SLOPE_STEEP`'s `step_y = 3` via `CPX #2 -> Carry=1 ->
TXA; ADC #0` kept total `UpdateBall` growth to **`+15` bytes** (`<= 16 B` slack
before `ApplyBallRebound` at `$F500`). Meanwhile `zoneSlopeTbl` (`19 B`) and
extended `PredictBallY` (`74 B`) fit inside `$F500..$F5DB`, leaving `37 B` free
before `ProcessHitEffects` (`$F600`) with zero page crossings and **`+0 B`
total ROM growth**.

### AI Prediction Accuracy & Gameplay Balance

- **Prediction accuracy:** Validated directly against real `UpdateBall`
  trajectories across `SLOPE_FLAT`, `SLOPE_DIAG`, and `SLOPE_STEEP` (`bx =
  72..120`, all tiers, with and without wall reflections): error is **`<= 2`
  scanlines** (`<= 1` scanline from `x = 72`), well inside the 18-row paddle.
- **Real-ROM steep-shot balance (`hits ∈ {6, 12}`, `48` shots across `P1Y ∈ {15,
  83, 150}`):** `8` shots are physically impossible at `1.5` sl/f; of the `40`
  physically reachable steep bank shots, the updated AI defends **`26 / 40`
  (`65.0%`)** — avoiding the un-updated `0.25:1` fallback collapse while leaving
  `35.0%` of reachable steep bank shots (+ `8` impossible corner shots) as
  effective offensive weapons for skilled human players.

## Timing Impact

Before (Round 18B, `1984e3b`):
- Frame scanlines: `262 / 262`
- Kernel worst / slack: `54 / 76` cycles (`22` slack)
- VBLANK menu work: `2420` cycles
- VBLANK 2P worst (`2p_high_x_2missiles`): `4566` cycles (margin `+298`)
- VBLANK 1P AI decision (M0 flying, P0 move): `~3809..3917` cycles (margin `+947..+1055`)
- Overscan loop / worst pre-loop: `4` / `439` cycles (`(380, 456]`)

After (Round 19B):
- Frame scanlines: **`262 / 262`** (unchanged)
- Kernel worst / slack: **`54 / 76` cycles (`22` slack)** (unchanged)
- VBLANK menu work: **`2420` cycles** (unchanged)
- VBLANK 2P `SLOPE_DIAG`/`FLAT` (`2p_high_x_2missiles`): **`4566` cycles (margin `+298`, unchanged)**
- VBLANK 2P true worst including `SLOPE_STEEP` (`2p_high_x_steep_2missiles`): **`4666` cycles (margin `+198` cycles)**
- VBLANK 1P AI decision (`SLOPE_STEEP`, M0 flying, P0 move): **`~3851..3885` cycles (margin `+979..+1013` cycles)**
- Overscan loop / worst pre-loop: **`4` / `441` cycles** (`+2` cycles on `SCORE_KO + rebound`, `15` cycles below `K+456`)

## Memory Impact

Before:
- ROM used: `2576 / 4096` bytes (`1520` available, `62.9%`)
- RAM used: `97 / 128` bytes (`31` available HW, `15` below `112`-byte budget)

After:
- ROM used: **`2576 / 4096` bytes (`+0` bytes; absorbed into existing `ALIGN 256` slack)**
- RAM used: **`97 / 128` bytes (`+0` bytes; reuses `ball_slope = 2`, `ball_suby`, and `tempCount`)**

## Tests

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes ROM).
- `python tools/test.py`: **392 tests ran, 0 failures, 5 skipped** (POSIX-only mocks on Windows), including 8 comprehensive test methods in `tests/test_extreme_rebounds.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4666`, `vblank_margin = 198`, `overscan_worst = 441`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Known Limitations & Stella Manual Validation Checklist

- **Interactive Stella GUI visual check pending (not run in headless CLI):**
  - Extreme zones (`u = 0..2` and `16..18`) span `3` contact rows (`1` grazing +
    `2` full rows); manual playtesting in Stella should confirm whether `3` rows
    feel rewarding on a joystick/keyboard or if `4/3/5/3/4` is ever desired.
  - **Manual checklist:**
    1. Launch `stella build/wizard-duel.bin` with scanline overlay (`Alt+L`) and
       confirm steady `262 (NTSC)` across menu, 1P, 2P, DUEL, and SCORE.
    2. In 2P (`COLOR`), strike the ball with P0's **tip (`0..2` / `16..18`)**,
       **mid-wing (`3..6` / `12..15`)**, and **center (`7..11`)**: verify five
       clearly distinct angles and intentional bank shots off top/bottom walls.
    3. Switch `COLOR/BW` to **1P (B/W)**: test extreme bank shots against the AI
       at slow and fast rally speeds; confirm the AI anticipates `1.5:1` bounces
       once past mid-court (`x >= 72`) while still being beatable with well-aimed
       edge/corner plays.
    4. Stress-test 2P continuous movement + rapid dual missile fire during
       high-speed extreme rebounds; confirm zero screen jitter or scanline slip.
