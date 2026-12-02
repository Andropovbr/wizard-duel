# Wizard Duel — Technical Study: AI with Interception Prediction (Round 18A)

**Status:** Technical analysis only (no gameplay code modified)  
**Baseline:** `main` @ `0ab0700` (after PR #18 / Round 17)

---

## 1. Current Hardware Baseline (`main` @ `0ab0700`)

| Metric | Value | Limit / Notes |
| --- | --- | --- |
| ROM used | `2576 / 4096 B` (`62.9%`) | `1520 B` free; `16 B` slack before `$F500` (`ApplyBallRebound`), **`125 B` free `ALIGN 256` slack** between `zoneTbl` (`$F583`) and `ProcessHitEffects` (`$F600`) |
| RAM used | `97 / 128 B` (`75.8%`) | `31 B` free HW; `15 B` below `112 B` internal project budget |
| Kernel | `54 / 76` cycles (`22` slack) | Untouched |
| VBLANK (2P worst: `2p_high_x_2missiles`) | `4566` cycles | `+298` cycles margin (`UpdateAI` does not run in 2P) |
| VBLANK (1P AI decision + M0 flying + P0 move) | `~3873` cycles | **`~991` cycles margin** (`M1` is permanently inactive in 1P) |
| VBLANK (1P AI decision + no M0) | `~2934` cycles | `~1930` cycles margin |
| Overscan | `4` loops (`439` cycles worst pre-loop) | Window `(380, 456]`; `10` scanlines exact |
| Frame scanlines | `262 / 262` NTSC (`19912` cycles) | Exact |

---

## 2. Diagnosis of Current AI (`UpdateAI`)

### Exact Current Behavior (`src/main.asm:801-886`)

1. **Decision cadence (4 frames):** `UpdatePlayers` increments `ai_timer` once per gameplay frame (`INC ai_timer`) and computes the shared alternating step (`1` on odd frames, `2` on even frames -> `1.5` scanlines/frame average) in VBLANK scratch `evRow`. `UpdateAI` evaluates `ai_timer & %00000011 == 0`: on 1 out of 4 frames it recomputes `ai_dir`; on the other 3 frames it jumps straight to `.applyMove`.
2. **Target selection:**
   - If `ball_dx == DIR_RIGHT` (approaching P1): `target = ball_y` (ball's top row, `0..183`).
   - Otherwise (`DIR_LEFT`, receding): `target = P1_Y_INIT + AI_PADDLE_CENTER_OFFSET = 83 + 8 = 91` (arena center).
3. **Center alignment & deadzone:** Computes `P1_CENTER = P1Y + 8` (`AI_PADDLE_CENTER_OFFSET = 8`). Because the paddle spans `P1Y..P1Y+17` and the ball spans `ball_y..ball_y+1`, `P1Y + 8 == ball_y` places contact at `u = (ball_y + 1) - P1Y = 9`, the exact geometric center of `u ∈ [0..18]` (no off-by-one bug).
   - If `|P1_CENTER - target| <= AI_DEADZONE` (`2`): `ai_dir = AI_DIR_NONE (0)`.
   - If `P1_CENTER > target + 2`: `ai_dir = AI_DIR_UP (1)`.
   - If `target > P1_CENTER + 2`: `ai_dir = AI_DIR_DOWN (2)`.
4. **Movement execution:** `.applyMove` moves `P1Y` up or down by `evRow` (`1` or `2` scanlines) and clamps safely to `[PLAYER_Y_MIN (0), PLAYER_Y_MAX (166)]`. Every 4-frame window moves at most `6` scanlines (`1.5` sl/f).
5. **Available ball state already in zero-page RAM:** `ball_x` (`0..159`), `ball_y` (`0..183`), `ball_dx` (`+1`/`$FF`), `ball_dy` (`+1`/`$FF`), `ball_slope` (`SLOPE_DIAG=0`, `SLOPE_FLAT=1`), `ball_hits` (`0..12`), `ball_subx`, `ball_suby`.

### Root Causes of Fast-Diagonal Vulnerability

Measured across 528 scenarios (all tiers, both slopes, wall bounces, `P1Y ∈ {10, 83, 156}`):
- From centered `P1Y = 83` at `hits = 9` (`1.75 px/f`) and `hits = 12` (`2.00 px/f`), **100% of shots (`42/42`) are physically reachable** by a `1.5` sl/f paddle (max distance `83` sl <= `59 * 1.5 = 88.5` sl), yet the current AI saves only **`21.4%` (`9/42`) at `hits=9` and `19.0%` (`8/42`) at `hits=12`**.
- Across all starting positions, current AI saves only **`28/103` (`27.2%`)** of physically possible fast diagonals (`76` avoidable misses overall).

Two structural flaws explain this:
1. **Chasing pre-bounce direction (wrong way before a wall reflection):** When a diagonal ball heads toward the top/bottom wall before reaching P1, reactive tracking pulls P1 *toward the wall* — opposite to the post-bounce arrival row — leaving P1 stranded once the bounce occurs.
2. **Persistent lag + deadzone stall on `1.75–2.00` sl/f diagonals:** Even without a wall bounce, waiting for `ball_y` to move past `P1_CENTER ± 2` wastes early crossing frames while the ball opens a `0.25..0.50` sl/f vertical gap every frame that P1 can no longer close after the ball passes center.

Note on existing code: `UpdateAI`'s `.targetBelow` recomputes `target - P1Y - 8` instead of subtracting `P1_CENTER` (`X`), and `ball_y` vs `ball_y + 1` is already exact (`u = 9`). Neither causes the fast-diagonal failures; the root cause is purely the lack of interception anticipation.

---

## 3. Comparison of Three Prediction Alternatives

### Mathematical Property of Wizard Duel's Ball Physics

In `UpdateBall` (`src/main.asm:925-1049`):
- **`SLOPE_DIAG` (`ball_slope == 0`):** `step_y == step_x` on **every frame** (`1 + carry_x`), across **all** 5 speed tiers (`1.00..2.00 px/f`). Thus `|Δy / Δx| == 1.00` **identically**, independent of `ball_hits` and `ball_subx`!
- **`SLOPE_FLAT` (`ball_slope == 1`):** `ballFracFlatTbl` (`$40, $50, $60, $70, $80`) is `0.25 * vx` for every speed tier. Thus `|Δy / Δx| == 0.25 = 1/4` (`LSR; LSR`) across all 5 tiers!
- **Maximum wall reflections:** From P0 (`x = 20`) to P1's contact plane (`x = 138`), `Δx <= 118` px (and even from `x = 0`, `Δx <= 138 < BALL_Y_MAX = 183`). Therefore, under `SLOPE_DIAG` (`1:1`) and `SLOPE_FLAT` (`0.25:1`), **at most ONE wall reflection is mathematically possible** before arriving at P1.

Verified exhaustively against exact `UpdateBall` physics across all 5 tiers, all launch rows, and 749 wall-bounce trajectories:
- `SLOPE_DIAG` max prediction error: **`1` scanline** (only when `step_x = 2` crosses `x = 138` at `x = 139`).
- `SLOPE_FLAT` max prediction error: **`0` scanlines** (or `±1` with nonzero initial `ball_suby`, negligible against an 18-row paddle).

### Alternative A — Geometric Prediction (Closed-Form, No Mult/Div)

- **Mechanism:** On AI decision frames when `ball_dx == DIR_RIGHT`, compute `dx = max(0, P1_INTERCEPT_X - ball_x)`. If `SLOPE_DIAG`, `dy_tot = dx`; if `SLOPE_FLAT`, `dy_tot = dx >> 2` (`LSR; LSR`). Unfold vertically and apply single-bounce mirror reflection:
  - `DIR_DOWN`: `s = ball_y + dy_tot`; if `Carry=1` or `s > 183`, reflect using the exact mod-256 identity `(s EOR #$FF) + 111` (works identically whether `ball_y + dy_tot` is in `184..255` or `256..321`!).
  - `DIR_UP`: `ball_y - dy_tot`; if `Carry=0` (borrow), reflect via `(A EOR #$FF) + 1`.
- **ROM:** `~48–56 B` (fits inside the **`125 B` free `ALIGN 256` slack** after `zoneTbl` -> **`+0 B` total ROM**!).
- **RAM:** **`0 B`** (uses `A`, `Y`, and existing `tempSwap`).
- **Cycles:** **`~38–48` cycles worst case** on 1P AI decision frames only (every 4th frame); **`0` cycles in 2P mode**.
- **Risk:** Lowest complexity, zero timing risk (`~991` cycles 1P VBLANK margin), 100% deterministic, zero page-crossing branches if placed inside `$F583..$F5FF`.

### Alternative B — Simplified Step-by-Step Simulation (Per Decision Frame)

- **Mechanism:** Copy `(ball_x, ball_y, ball_dy, ball_subx, ball_suby)` into scratch RAM and run a simplified loop stepping `x += 1` (or exact `UpdateBall` steps) until `x >= 138`.
- **Iterations:** Up to **`118` iterations** (`x = 20..138` at `1 px/step`, or `59..118` at actual speed).
- **Cycles:** Even an ultra-tight 25-cycle loop costs `118 * 25 = 2,950` cycles worst case — **catastrophically exceeds the `~991` cycles of 1P VBLANK margin**, causing 263–266 scanline frame overruns! Even a coarse `4 px/step` loop (30 iterations * ~35 cycles = `~1,050` cycles) still threatens 1P VBLANK and introduces `±4` scanline bounce inaccuracy.
- **RAM:** `4–6` scratch bytes (would have to share `BuildEvents` temps or allocate RAM).
- **ROM:** `~70–110 B`.
- **Verdict:** **Inviable** on the Atari 2600 VBLANK budget.

### Alternative C — Incremental Multi-Frame Prediction

- **Mechanism:** Spread Alternative B's simulation across multiple frames (e.g., `8` steps/frame over `15` frames) using persistent state `(sim_x, sim_y, sim_dy, sim_valid, ai_pred_y)`.
- **ROM:** `~110–160 B` (state machine + invalidation hooks in `ApplyBallRebound` and `ResetRally`).
- **RAM:** **`+4 to +5` persistent bytes** (`97 -> 101..102 / 128 B`; cannot reuse VBLANK scratch because state must survive across frames!).
- **Cycles:** `~200–250` cycles/frame in 1P VBLANK, plus invalidation overhead in Overscan (`ApplyBallRebound` is tightly equalized inside `(K+380, K+456]`!).
- **Latency:** `8–15` frames of delay after every P0 rebound before a valid prediction exists (at `2.00 px/f`, `15` frames is already 25% of the crossing!).
- **Verdict:** Strictly inferior to Alternative A on every single dimension (ROM, RAM, cycles, Overscan risk, latency, and code complexity).

### Summary Comparison Table

| Criterion | A. Geometric (Distance-Gated) | B. Simplified Simulation | C. Incremental Multi-Frame |
| --- | --- | --- | --- |
| Additional ROM (net) | **`+0 B`** (`~52 B` in `$F583` slack) | `+70..110 B` | `+110..160 B` |
| Additional RAM | **`0 B`** (`97 / 128 B`) | `0 B` (scratch) or `+4 B` | **`+4..5 B`** (`101..102 / 128 B`) |
| Cycles / 1P frame (worst) | **`+38..48 c`** (every 4th frame) | **`+1,050..2,950 c` (OVERRUN)** | `+200..250 c` every frame |
| Cycles / 2P frame | **`0 c`** | `0 c` | `0 c` |
| VBLANK / Overscan risk | **None** (`~940 c` 1P margin left) | **Severe (263+ scanlines)** | **Moderate** (Overscan invalidation) |
| Accuracy vs real physics | **`<= 1` scanline** | `0..4` scanlines | `0..1` scanline (after 8–15f lag) |
| Test & maintenance effort | **Low** (pure closed-form math) | Medium | High (state machine + invalidation) |

---

## 4. Interception Geometry & Edge Cases

- **Horizontal interception plane:** `P1_INTERCEPT_X = PLAYER2_X + 2 = 138` (first lit pixel of `PADDLE_BITS = %00111100` at `PLAYER2_X = 136`; lit span `138..141`). If `ball_x >= 138`, clamp `dx = 0` so target falls back to `ball_y`.
- **Paddle vertical span & ideal target:** Paddle covers `P1Y..P1Y+17`; ball covers `ball_y..ball_y+1`. Comparing `P1_CENTER = P1Y + 8` against `y_pred` aligns the arrival to `u = 9` (exact center of `0..18`), giving `±9` scanlines of margin in both directions.
- **Quasi-horizontal (`SLOPE_FLAT`):** `dy_tot = dx >> 2` (`0..34` scanlines), reflected identically if near top/bottom wall.
- **Diagonal (`SLOPE_DIAG`):** `dy_tot = dx` (`0..138` scanlines), with exact single-bounce mirror reflection at `0` and `183`.
- **Near arena edges (`y_pred < 8` or `y_pred > 174`):** `P1Y` naturally clamps to `0` (`P1_CENTER = 8`) or `166` (`P1_CENTER = 174`), still intercepting `y = 0` (`u = 1`) and `y = 183` (`u = 18`) cleanly.
- **Receding ball (`ball_dx == DIR_LEFT`):** Unchanged — skip prediction completely and return to `P1_Y_INIT + 8 = 91`.
- **Physically impossible interceptions:** P1 still moves toward `y_pred` at its legal `1.5` sl/f cap, arriving as close as physically possible without jitter or erratic reversal.

---

## 5. Empirical Experiments & Balancing Analysis

### Key Discovery: Pure Full-Court Prediction Makes the AI Invincible

Simulating 528 single-shot scenarios (4 speeds × 2 slopes × 2 directions × 3 AI start positions × 11 launch rows) plus **36 long multi-rebound rallies** against an actively aiming P0 player (alternating top/bottom/center zones):

| AI Variant | Physically Possible Saved | Avoidable Misses | Fast Diag (`hits=9,12`) Poss. Saved | Wall-Bounce Poss. Saved | 36-Rally P0 Win Rate (avg hits) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `current_reactive` (main) | `378/454` (`83.3%`) | `76` (`16.7%`) | `28/103` (`27.2%`) | `146/188` (`77.7%`) | `30/36` (`83.3%`, avg `9.5`) |
| `geo_full` (predict from `x=20`) | `452/454` (`99.6%`) | `2` (`0.4%`) | `102/103` (`99.0%`) | `188/188` (`100.0%`) | **`0/36` (`0.0%`, avg `10.4`)** |
| `geo_dx_half` (50% lookahead) | `452/454` (`99.6%`) | `2` (`0.4%`) | `102/103` (`99.0%`) | `188/188` (`100.0%`) | **`0/36` (`0.0%`, avg `11.0`)** |
| `geo_x64_track` (`ball_y` if `x<64`, geo if `x>=64`) | `427/454` (`94.1%`) | `27` (`5.9%`) | `77/103` (`74.8%`) | `179/188` (`95.2%`) | `17/36` (`47.2%`, avg `10.4`) |
| **`geo_x72_track` (`ball_y` if `x<72`, geo if `x>=72`)** | **`425/454` (`93.6%`)** | **`29` (`6.4%`)** | **`75/103` (`72.8%`)** | **`177/188` (`94.1%`)** | **`19/36` (`52.8%`, avg `10.4`)** |
| `geo_x80_track` (`ball_y` if `x<80`, geo if `x>=80`) | `416/454` (`91.6%`) | `38` (`8.4%`) | `66/103` (`64.1%`) | `172/188` (`91.5%`) | `21/36` (`58.3%`, avg `10.4`) |
| `geo_x64_center` (wait center if `x<64`, geo if `x>=64`) | `426/454` (`93.8%`) | `28` (`6.2%`) | `91/103` (`88.3%`) | `174/188` (`92.6%`) | `19/36` (`52.8%`, avg `9.4`) |

*(74 of 528 single shots are physically impossible regardless of AI algorithm because the ball reaches P1 faster than a `1.5` sl/f paddle can cross from the opposite corner.)*

### Why Distance-Gated Geometric Prediction (`geo_x72_track`) Is Optimal

- **`geo_full`** is **too strong** (`0/36` human wins in multi-rebound rallies, `99.6%` of reachable shots saved) because it instantly computes the exact post-bounce arrival pixel the moment P0 strikes the ball.
- **`geo_x72_track`** (reactive tracking of `ball_y` while `ball_x < AI_PREDICT_X_MIN = 72`, switching to exact geometric interception once `ball_x >= 72`):
  - Raises fast-diagonal defense from **`27.2%` -> `72.8%`** (and wall-bounce defense from **`77.7%` -> `94.1%`**).
  - Preserves an engaging, beatable AI (**`52.8%`** human win rate for an aiming player in long rallies, with `10.4` average hits per rally).
  - Looks organic and human-like: the AI starts drifting with the shot early, locks onto the exact interception once the ball nears mid-court, and can genuinely be outplayed by sharp bank shots that bounce off P0's half or by high-speed cross-court corner mix-ups.
  - Tuning difficulty later is a **single 1-byte constant** (`AI_PREDICT_X_MIN`, e.g. `64`, `72`, or `80`).

---

## 6. Recommended Architecture for Round 18B

### Algorithm (`PredictBallY` + `AI_PREDICT_X_MIN = 72`)

- **Constants (`src/constants.inc`):**
  - `AI_P1_INTERCEPT_X = PLAYER2_X + 2` (`138`)
  - `AI_PREDICT_X_MIN  = 72` (ball X threshold where geometric interception activates)
- **Variables:** **None added** (`0 B` RAM). Uses `A`, `Y`, and existing `tempSwap`.
- **Placement:** Place `PredictBallY` (~52 bytes) in the `125 B` free `ALIGN 256` slack immediately after `zoneTbl` (`$F583..$F5FF`), before `ProcessHitEffects` (`$F600`). Net ROM delta: **`+0 bytes` (`2576 / 4096 B`)**.

### Pseudocode

```text
if ball_dx != DIR_RIGHT:
    target = P1_Y_INIT + AI_PADDLE_CENTER_OFFSET   ; 91 (return to center)
else if ball_x < AI_PREDICT_X_MIN:
    target = ball_y                                ; reactive tracking in opponent half
else:
    dx = max(0, AI_P1_INTERCEPT_X - ball_x)        ; 0..66 (or 0..138 if threshold lowered)
    dy = dx if (ball_slope == SLOPE_DIAG) else (dx >> 2)
    if ball_dy == DIR_DOWN:
        s = ball_y + dy                            ; 8-bit sum + Carry
        if Carry == 1 or s > BALL_Y_MAX:
            target = ((s ^ 0xFF) + 111) & 0xFF     ; exact mirror: 366 - true_sum
        else:
            target = s
    else:                                          ; DIR_UP
        if ball_y >= dy:
            target = ball_y - dy
        else:
            target = dy - ball_y                   ; exact mirror off y = 0
```

### Integration, Tests & Acceptance Criteria for Round 18B

- **Affected routines:** `UpdateAI` (`src/main.asm`, replaces `LDA ball_y` at `.targetBall` with `JSR PredictBallY`), new `PredictBallY` subroutine after `zoneTbl`, constants in `src/constants.inc`. Zero changes to `UpdateBall`, `ApplyBallRebound`, `UpdatePlayers`, `BuildEvents`, `KernelLoop`, `OverscanWait`, or 2P paths.
- **Test strategy (`tests/test_ai_prediction.py`):**
  1. Direct formula accuracy checks (`SLOPE_DIAG` and `SLOPE_FLAT`, `DIR_UP`/`DIR_DOWN`, no bounce and single bounce top/bottom, `ball_y + dy > 255` wraparound case, `ball_x >= 138` fallback).
  2. Distance-gating check (`ball_x < AI_PREDICT_X_MIN` tracks `ball_y`; `ball_x >= AI_PREDICT_X_MIN` targets predicted intercept).
  3. Receding ball (`DIR_LEFT`) still returns to center (`91`), 4-frame reaction delay preserved, `1.5` sl/f cap preserved, no AI firing.
  4. Fast-diagonal & wall-bounce defense regression (verify significant save-rate improvement over Round 17 reactive baseline while proving AI remains beatable on fast cross-court/corner rallies).
  5. Full 262-scanline stress test (1P AI decision + M0 flying + P0 moving + fast diagonals, plus unchanged 2P worst case `4566` cycles).
- **Hard limits for Round 18B:**
  - `ROM <= 4096 B` (expected: **`2576 B`, `+0 B`**)
  - `RAM <= 112 B` (expected: **`97 B`, `+0 B`**)
  - `Frame == 262` scanlines (`19912` cycles) across all menu/1P/2P scenarios
  - `Kernel == 54 / 76` cycles, `VBLANK 2P == 4566` (`+298` margin), `Overscan == 4` loops (`439` cycles)
