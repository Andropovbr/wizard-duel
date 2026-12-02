# Change: Directional Ball Rebounds Across Three Paddle Zones (Round 16B)

## Objective

Implement three deterministic ball trajectories determined by the vertical
contact region on the paddle (`top`, `center`, `bottom`), so the player can
intentionally aim rebounds and challenge the defensive 1P AI without introducing
any artificial randomness, while preserving exact NTSC 262-scanline stability,
the 54/76-cycle visible kernel, and all Round 15/16A timing margins.

## Added

- `src/constants.inc`:
  - `SLOPE_DIAG = 0` (1.00:1 diagonal trajectory coupled to progressive horizontal speed).
  - `SLOPE_FLAT = 1` (0.25:1 quasi-horizontal trajectory via fractional vertical accumulator).
  - `ZONE_U_MAX = 18`, `ZONE_TOP_MAX = 5`, `ZONE_CENTER_MAX = 12` defining the
    clamped contact zone `u = clamp((ball_y + 1) - paddle_y, 0, 18)`.
- `src/main.asm`:
  - Two zero-page variables (`VARS`, +2 bytes RAM, `$DF-$E0`):
    - `ball_slope` (`0 = SLOPE_DIAG`, `1 = SLOPE_FLAT`)
    - `ball_suby` (fractional accumulator for `SLOPE_FLAT`)
  - `ballFracFlatTbl` (13 bytes, `$40, $50, $60, $70, $80` mapped over
    `ball_hits = 0..12`, representing exact `0.25 * vx` vertical increments).
  - `zoneTbl` (19 bytes, page-aligned with `ApplyBallRebound`):
    - `u = 0..5` -> `DIR_UP` (`$FF`)
    - `u = 6..12` -> `0` (center marker: select `SLOPE_FLAT` and preserve incoming `ball_dy`)
    - `u = 13..18` -> `DIR_DOWN` (`$01`)
- `tests/test_directional_rebound.py`: 15 automated end-to-end tests driving the
  assembled ROM on `tools/emu6502.py`, covering all three zones on P0 and P1,
  symmetry, boundary clamping (`u < 0` and `u > 18`), center-zone `ball_dy`
  preservation, mirror wall reflections at 1- and 2-scanline steps, progressive
  speed coupling (`ball_hits = 0..12`), `ResetRally` / `InitGame` reset,
  wrong-side/multi-frame overlap immunity, dead-player immunity, no missed
  collisions across speeds/zones, 262-scanline stability across DUEL/SCORE/1P
  AI/stress scenarios, and a 1P AI rally test showing center-zone shots reach the
  right wall past the AI.

## Changed

- `src/constants.inc`:
  - `OVERSCAN_LOOP_COUNT` lowered from `5` to `4` so the equalized
    `ApplyBallRebound` anchors cleanly inside the `(K+380, K+456]` overscan
    window with generous margin on both sides.
- `src/main.asm`:
  - `ResetRally`: resets `ball_slope = SLOPE_DIAG` and `ball_suby = 0` alongside
    `ball_hits`, `ball_subx`, and `ball_dy = DIR_DOWN`.
  - `UpdateBall`:
    - Preserves the horizontal carry (`0` or `1` extra pixel from `ball_subx`)
      in `X` while keeping clamped `ball_hits` (`0..12`) in `Y`.
    - For `SLOPE_DIAG`, computes `step_y = 1 + X` (`1..2` scanlines/frame),
      keeping the diagonal slope strictly `1.00:1` at every progressive speed tier.
    - For `SLOPE_FLAT`, adds `ballFracFlatTbl,Y` to `ball_suby` and advances
      `0` or `1` scanline when carry overflows (`0.25:1` slope across all tiers).
    - Replaces equality-only wall bounces with exact mirror reflection at
      `BALL_Y_MIN` (`0`) and `BALL_Y_MAX` (`183`): e.g. `182 + 2 -> 182`,
      `183 + 2 -> 181`, `1 - 2 -> 1`, `0 - 2 -> 2`.
  - `ApplyBallRebound`:
    - Page-aligned (`ALIGN 256`) with `reboundTbl`, `reboundIncTbl`, and
      `zoneTbl` so no branch or table read crosses a page boundary.
    - When `reboundIncTbl,Y == 1` (valid direction-reversing contact on P0 or
      P1), selects the contacted paddle's `P0Y`/`P1Y`, computes unsigned
      overflow-proof `u = clamp((ball_y + 1) - paddle_y, 0, 18)`, resets
      `ball_suby = 0`, and applies `zoneTbl,X` (`top`/`bottom` -> `SLOPE_DIAG` +
      forced `DIR_UP`/`DIR_DOWN`; `center` -> `SLOPE_FLAT` + preserved `ball_dy`).
    - Equalizes the non-rebound path (`LDX #12` delay loop = 70 cycles) and adds
      a shared 16-cycle tail pad so every call completes in `117..127` cycles
      (including `RTS`).
- `tools/benchmark.py`:
  - Added `SCORE_KO + rebound` `(1, 1, 1, 0x80, 0x80, 0, 0x40)` to
    `measure_overscan_worst()` so the benchmark explicitly covers the heaviest
    overscan combination.
- `tests/test_ball.py`, `tests/test_memory.py`, `tests/test_rom.py`:
  - Updated `Mini6502` (`EOR #imm`, `INX`), RAM usage expectations (`95 -> 97`
    bytes), and required symbol/RAM range checks (`ball_slope`, `ball_suby`,
    `ballFracFlatTbl`, `zoneTbl`).
- `docs/benchmarks/latest.md`, `docs/benchmarks/history.csv`,
  `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`, `docs/en/timing.md`,
  and `docs/pt-BR/timing.md` updated.

## Technical Reasoning

### Paddle Zone Geometry and Overflow-Safe Clamping

With `PLAYER_HEIGHT = 18` rows (`paddle_y .. paddle_y + 17`) and `BALL_HEIGHT = 2`
rows (`ball_y .. ball_y + 1`), defining `u = (ball_y + 1) - paddle_y` places the
entire legal overlap span on `u in [0, 18]`:

| `u` range | Paddle region | Trajectory | `ball_slope` | `ball_dy` | Slope (`|vy/vx|`) |
| --------- | ------------- | ---------- | ------------ | --------- | ----------------- |
| `0..5`    | Top (6 rows)  | Diagonal up | `SLOPE_DIAG` (0) | `DIR_UP` (`$FF`) | `1.00:1` |
| `6..12`   | Center (7 rows) | Quasi-horizontal | `SLOPE_FLAT` (1) | preserved | `0.25:1` |
| `13..18`  | Bottom (6 rows) | Diagonal down | `SLOPE_DIAG` (0) | `DIR_DOWN` (`$01`) | `1.00:1` |

Because `ball_y` can be up to `183` and `paddle_y` as low as `0`, the unsigned
difference `(ball_y + 1) - paddle_y` can reach `184 > 127`. Checking bit 7
(`BMI`) would misinterpret large positive differences as negative and clamp them
to `0` (top) instead of `18` (bottom). Using `SEC; SBC tempCount` and branching
on the 6502 Carry flag (`BCS .uNonNeg`) avoids 8-bit signed wraparound cleanly:
carry clear means `ball_y + 1 < paddle_y` (clamp to `0`), carry set means
non-negative unsigned difference (compare `CMP #ZONE_U_MAX` and clamp to `18`).

### Coupling Vertical Speed to Progressive Horizontal Acceleration

Keeping a fixed 1-scanline vertical step while horizontal speed doubles from
`1.00` to `2.00` px/frame would flatten diagonals as rallies speed up. Instead,
`UpdateBall` reuses the horizontal carry already produced by `ball_subx +
ballFracTbl,Y` (in `X = 0/1`) so `SLOPE_DIAG` steps `1 + X` scanlines/frame
(`1.00:1` at every tier) and `SLOPE_FLAT` accumulates `ballFracFlatTbl,Y`
(`$40, $50, $60, $70, $80` = `0.25 * vx`) into `ball_suby`. Because `ball_dy` is
preserved in the center zone and never set to `0`, the ball can never lock into
an infinite horizontal loop.

### Mirror Wall Reflection

At higher speeds (`ball_hits >= 3`), `SLOPE_DIAG` frequently takes 2-scanline
vertical steps. A naive equality check (`CMP #BALL_Y_MAX`) would miss `182 + 2 =
184` or clamp `183 + 2 -> 183`, causing a frame stall or out-of-bounds row.
Mirror reflection folds overshoot back into `[0, 183]`:

- Bottom wall (`new_y > 183`): `ball_y = 2 * BALL_Y_MAX - new_y` (`366 - new_y`,
  implemented via `EOR #$FF; CLC; ADC #111` since `(255 - new_y) + 111 = 366 -
  new_y`) and `ball_dy = DIR_UP`.
- Top wall (`ball_y - step < 0`, borrow / carry clear): `ball_y = 0 - new_y`
  (`EOR #$FF; CLC; ADC #1`) and `ball_dy = DIR_DOWN`.

### Overscan Re-Anchoring (`OVERSCAN_LOOP_COUNT = 5 -> 4`)

Before Round 16B, `OverscanWait`'s first `STA WSYNC` landed at `K+326..K+360`
(theoretical worst `K+369`) inside `(K+304, K+380]`, leaving only ~11–20 cycles
of headroom before `K+380`. Adding `ApplyBallRebound`'s zone calculation
(~50–64 cycles) pushed heavy overscan frames (`DUEL_all + rebound`,
`SCORE_KO + rebound`) past `K+380`, producing 263-scanline frames.

Rather than squeezing fragile branch tricks under `K+380`, we page-aligned
`ApplyBallRebound`, equalized the non-rebound path (`70` cycles via `LDX #12`)
plus a shared `16`-cycle tail pad, and reduced `OVERSCAN_LOOP_COUNT` from `5` to
`4`. Every path now lands in **`K+393..K+439`** inside `(K+380, K+456]` with
`>= 13` cycles of margin above `K+380` and `>= 17` cycles below `K+456`.

### Rejected Approaches

- **Trying to fit zone calculation inside the `OVERSCAN_LOOP_COUNT = 5` window
  `(K+304, K+380]`:** Rejected because `SCORE_KO + rebound` reached `K+410+`,
  making any attempt to stay below `K+380` impossible without breaking
  `ProcessHitEffects` or `ProcessCollisions`.
- **Signed (`BMI`) clamping of `u`:** Rejected because `ball_y - paddle_y` can
  exceed `127` when the ball is far below the paddle, which would wrap to a
  negative signed byte and misclassify bottom contacts as top contacts.
- **`CPY #4` in `ApplyBallRebound`:** Replaced with `TYA; CMP #4` because
  `tools/emu6502.py` does not implement opcode `$C0` (`CPY #imm`) and keeping
  the emulator unchanged avoided unrelated tooling churn.

## Timing Impact

Before (Round 16A baseline, `ff331f1`):
- Frame scanlines: `262` (`19912` cycles)
- Kernel worst case: `54 / 76` cycles (best `38`, slack `22`)
- VBLANK menu work: `2420` cycles
- VBLANK gameplay worst work: `4566` cycles (`2p_high_x_2missiles`, margin `+298`)
- Overscan loop: `5` (worst pre-loop `360` cycles, window `(304, 380]`)

After (Round 16B):
- Frame scanlines: **`262` (`19912` cycles)** across all menu, gameplay, rebound, KO, and stress scenarios
- Kernel worst case: **`54 / 76` cycles** (unchanged)
- VBLANK menu work: **`2420` cycles** (unchanged)
- VBLANK gameplay worst work: **`4566` cycles** (`2p_high_x_2missiles`, margin **`+298`**, unchanged — `UpdateBall` runs before `PositionPlayers`'s initial `STA WSYNC`)
- Overscan loop: **`4`** (all paths `393..439` cycles inside `(380, 456]`, worst `439` cycles on `SCORE_KO + rebound`)

## Memory Impact

Before:
- ROM used: `2320 / 4096` bytes (`1776` available, `56.6%`)
- RAM used: `95 / 128` bytes (`33` available HW, `17` below `112`-byte project budget)

After:
- ROM used: **`2576 / 4096` bytes (`+256` bytes due to `ALIGN 256` page alignment for `ApplyBallRebound`, `1520` available, `62.9%`)**
- RAM used: **`97 / 128` bytes (`+2` bytes: `ball_slope`, `ball_suby`; `31` available HW, `15` below `112`-byte project budget)**

## Tests

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes ROM).
- `python tools/test.py`: **362 tests ran, 0 failures, 5 skipped** (POSIX-only mocks on Windows), including 15 new tests in `tests/test_directional_rebound.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Known Limitations & Stella Manual Validation Checklist

- **Interactive Stella GUI visual check not run in headless CLI session:**
  automated verification covered `emu6502.py` physics/timing and `stella -rominfo`,
  so interactive gameplay feel and visual inspection in Stella must be confirmed
  manually using this checklist:
  1. Launch `stella build/wizard-duel.bin` with the scanline overlay (`Alt+L`)
     and confirm steady `262 (NTSC)` scanlines in `STATE_MENU` and during active
     play.
  2. Enter `MODE_DUEL` (`RESET`) in 2P (`COLOR`) and deliberately strike the ball
     with P0's **top edge** (ball rises diagonally), **center** (ball travels
     nearly horizontally keeping its gentle vertical drift), and **bottom edge**
     (ball descends diagonally). Repeat on P1 to confirm left/right symmetry.
  3. Let a rally build speed (6+ rebounds) and confirm diagonal trajectories stay
     visually ~45° at high speed and bounce cleanly off the top and bottom walls
     without sticking or clipping.
  4. Switch `COLOR/BW` to **1P (B/W)** and test aiming center-zone and
     corner-zone rebounds against the defensive AI; confirm directional shots
     create genuine scoring opportunities past the AI.
  5. Test both `MODE_DUEL` and `MODE_SCORE` across goals, KOs, and `ResetRally`,
     confirming trajectory resets to the initial diagonal serve and `262`
     scanlines never wobble.

## Next Logical Steps

- Collect visual/playtest feedback on the three-zone feel (`0..5`, `6..12`,
  `13..18`) and `0.25:1` flat slope ratio against the 1P AI before deciding
  whether any future round should adjust zone proportions or add further
  gameplay mechanics.
