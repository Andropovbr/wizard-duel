# Wizard Duel — Technical Study: Five-Zone Extreme Rebounds (Round 19A)

**Status:** Technical analysis only (no gameplay code modified)  
**Baseline:** `main` @ `1984e3b` (after PR #19 / Round 18B)

---

## 1. Current Hardware & ROM Alignment Baseline (`main` @ `1984e3b`)

| Metric | Value | Alignment / Slack Notes |
| --- | --- | --- |
| ROM used | `2576 / 4096 B` (`62.9%`) | `1520 B` free overall; **`16 B`** slack before `ApplyBallRebound` (`$F500`), **`67 B`** slack after `PredictBallY` (`$F5BD..$F600`), **`123 B`** slack after `PosObject` (`$F985..$FA00`) |
| RAM used | `97 / 128 B` (`75.8%`) | `31 B` free HW; `15 B` below `112 B` internal project budget |
| Kernel | `54 / 76` cycles (`22` slack) | Untouched |
| VBLANK 2P worst (`2p_high_x_2missiles`) | `4566` cycles (`+298` margin) | `PositionPlayers` starts at cycle `587` (`21` cycles below the `608` scanline boundary) |
| VBLANK 1P AI decision (M0 flying, P0 move) | `~3809..3917` cycles | `+947..+1055` cycles margin (`PredictBallY`: `17..60` cycles) |
| Overscan | `4` loops (`439` cycles worst pre-loop) | Window `(380, 456]`; `17` cycles below `K+456` |
| Frame scanlines | `262 / 262` NTSC (`19912` cycles) | Exact |

---

## 2. Five-Zone Paddle Contact Division

Contact offset remains unchanged: `u = clamp((ball_y + 1) - paddle_y, 0, 18)` (`19` integer values centered at `u = 9`; exact symmetry `u <-> 18 - u`). Note that `u = 0` (`ball_y = paddle_y - 1`) and `u = 18` (`ball_y = paddle_y + 17`) are 1-row grazing edge contacts.

| Partition | Ext. Top | Mid Top | Center | Mid Bot | Ext. Bot | Widths | Evaluation for Atari 2600 Joystick (`1.5` sl/f) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **`3/4/5/4/3` (Recommended)** | `0..2` | `3..6` | `7..11` | `12..15` | `16..18` | `3, 4, 5, 4, 3` | Exact symmetry (`9±2`, `9±6`, `9±9`); extreme zones (`1` graze + `2` full rows, `15.8%` each) reward deliberate edge-clipping without accidental triggers; keeps a comfortable `5`-row flat center (`26.3%`) and `4`-row intermediate diagonals (`21.1%`). |
| `4/3/5/3/4` | `0..3` | `4..6` | `7..11` | `12..14` | `15..18` | `4, 3, 5, 3, 4` | Wider extremes (`21.1%`) easier to hit intentionally, but shrinks intermediate diagonals to `3` rows (narrower than extreme). Viable playtest fallback. |
| `2/4/7/4/2` | `0..1` | `2..5` | `6..12` | `13..16` | `17..18` | `2, 4, 7, 4, 2` | Keeps `7`-row center, but `0..1` (`1` graze + `1` full row, `10.5%`) is narrower than a single `2`-scanline paddle step — virtually accidental on a digital joystick. |
| `4/4/3/4/4` | `0..3` | `4..7` | `8..10` | `11..14` | `15..18` | `4, 4, 3, 4, 4` | Shrinks flat center to `3` rows (`15.8%`), making intentional quasi-horizontal shots unreliable. |

**Recommendation:** Adopt **`3 / 4 / 5 / 4 / 3`** (`0..2`, `3..6`, `7..11`, `12..15`, `16..18`), keeping `PLAYER_HEIGHT = 18` and all collision geometry unchanged.

---

## 3. Analysis of Extreme Slope Candidates (`1.5:1`, `2:1`, `3:1`)

Preserving Center = `0.25:1` (`SLOPE_FLAT`) and Intermediate = `1.00:1` (`SLOPE_DIAG`), we evaluate three extreme slope ratios across all five progressive horizontal speed tiers (`ball_hits = 0..12`):

### Vertical Speed (`vy` in scanlines/frame) Per Speed Tier

| Speed Tier (`ball_hits`) | `vx` (px/f) | `SLOPE_DIAG` (`1.0:1`) | **`1.5:1`** | **`2.0:1`** | **`3.0:1`** |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tier 0 (`0..2`) | `1.00` | `1.00` (`1`) | **`1.50` (`1..2`)** | `2.00` (`2`) | `3.00` (`3`) |
| Tier 1 (`3..5`) | `1.25` | `1.25` (`1..2`) | **`1.875` (`1..3`)** | `2.50` (`2..4`) | `3.75` (`3..6`) |
| Tier 2 (`6..8`) | `1.50` | `1.50` (`1..2`) | **`2.25` (`2..3`)** | `3.00` (`2..4`) | `4.50` (`3..6`) |
| Tier 3 (`9..11`) | `1.75` | `1.75` (`1..2`) | **`2.625` (`2..3`)** | `3.50` (`2..4`) | `5.25` (`3..6`) |
| Tier 4 (`12+`) | `2.00` | `2.00` (`2`) | **`3.00` (`3`)** | `4.00` (`4`) | `6.00` (`6`) |

### Hardware & Physics Checks

1. **Paddle collision tunneling:** Paddles are `4` px wide horizontally (`2` frames of overlap even at `vx = 2.00`) and `18` rows tall (`19` contact rows). None of `1.5:1` (`<= 3` sl/f), `2:1` (`<= 4` sl/f), or `3:1` (`<= 6` sl/f) can tunnel through the middle of a paddle, though `3:1`'s `6`-scanline jump causes coarse edge skips.
2. **Wall reflection in `UpdateBall`:** Current `UpdateBall` (`src/main.asm:1026-1061`) hardcodes `step_y ∈ {1, 2}` (`CPX #1; ADC #1` and `SBC #1`/`#2`). Any extreme slope requires generalizing vertical move/reflection to `step_y` in `A` or `tempCount` (`1..3`, `1..4`, or `1..6`):
   - Bottom wall: `y_new = ball_y + step_y` (max `183 + 6 = 189 < 255`, zero 8-bit overflow); if `y_new > 183`, mirror `y_ref = 183 - (y_new - 183) = 366 - y_new` (`177..182`) and flip `ball_dy = DIR_UP`.
   - Top wall: `ball_y - step_y`; if `Carry = 0` (borrow), mirror `y_ref = (A EOR #$FF) + 1 = step_y - ball_y` (`1..6`) and flip `ball_dy = DIR_DOWN`.
   - **Multiple reflections in one frame:** Impossible (`step_y <= 6 << BALL_Y_MAX = 183`).
3. **Zero-table, zero-RAM exact `step_y` computation:**
   - **`1.5:1`:** If `step_x == 2` (`X = 1`), `step_y = 3` (exact `1.5 * 2`); if `step_x == 1` (`X = 0`), add `$80` to existing `ball_suby` -> `step_y = 1 + Carry` (`1` or `2`, exact `1.50:1` across all 5 tiers!).
   - **`2.0:1`:** `step_y = step_x << 1` (`2` or `4`, exact `2.00:1`).
   - **`3.0:1`:** `step_y = step_x * 3` (`3` or `6`, exact `3.00:1`).
4. **Visual legibility (`BALL_HEIGHT = 2` scanlines at 60 Hz):**
   - `1.5:1` (`step_y <= 3`): at most a `1`-scanline gap at max speed -> smooth, crisp Pong trajectory.
   - `2.0:1` (`step_y <= 4`): `2`-scanline gap at max speed -> fast/aggressive, still legible.
   - `3.0:1` (`step_y <= 6`): `4`-scanline gap (`2x` ball height) at `hits >= 3` -> choppy/strobing and visually confusing.

---

## 4. Wall-Bank Plays (Horizontal vs. Vertical Reflection)

- Top (`y = 0`) and bottom (`y = 183`) arena walls **only invert `ball_dy`** (vertical velocity). They **never invert `ball_dx`** (horizontal travel toward the opponent).
- Over the P0-to-P1 crossing (`Δx = 118` px, height `183` sl):
  - `1.0:1` (`Δy = 118`): bounces only when aimed into the nearer wall.
  - **`1.5:1` (`Δy = 177 < 183`)**: **`96.7%`** of extreme shots intentionally bank off the top or bottom wall before reaching the opponent, with **`0.0%` double-bounces**!
  - `2.0:1` (`Δy = 236`): `70.7%` single-bounce + `29.3%` double-bounce.
  - `3.0:1` (`Δy = 354`): `92.8%` double-bounce (chaotic pinball).
- **Conclusion:** Strategic Pong-style bank shots are achieved **purely through steeper angles** (`1.5:1` optimal), preserving all existing rules and physics without any new wall mechanics.

---

## 5. Impact on Round 18B AI (`PredictBallY`)

### Critical Bug If `PredictBallY` Is Not Updated

In `src/main.asm:1568-1571`, `PredictBallY` checks `LDY ball_slope; BEQ .predDyReady` and sends *any* nonzero slope into `LSR; LSR` (`0.25:1`). Adding `SLOPE_STEEP = 2` without updating `PredictBallY` causes the AI to mispredict extreme shots as `0.25:1`, collapsing AI defense:
- `1.5:1`: `79.5%` -> **`43.2%`**
- `2.0:1`: `71.1%` -> **`11.8%`**
- `3.0:1`: `79.8%` -> **`16.7%`**

### Updating `PredictBallY` Under `AI_PREDICT_X_MIN = 72` (`dx_max = 66` px)

| Slope | `dy_max` at `x = 72` | Max bounces for `x >= 72` | Single-bounce formula (`(A EOR #$FF) + 111`) | Extra ROM / Cycles in `PredictBallY` |
| --- | ---: | ---: | --- | --- |
| **`1.5:1`** | **`99` (`< 183`)** | **1** (even from `x=20`: `177 < 183`!) | **100% exact (`<= 1` sl error)** | **`+12 B` / `+10 c`** (`dx + (dx >> 1)`) |
| `2.0:1` | `132` (`< 183`) | 1 (breaks if `X_MIN < 46`!) | Exact for `x >= 72` (`<= 2` sl error) | `+8 B` / `+6 c` (`ASL`) |
| `3.0:1` | **`198` (`> 183`)** | **2** | **BROKEN (`33` sl error; wraps out of `[0,183]`)** | `+35..50 B` / `+30..50 c` (needs multi-bounce loop) |

With `1.5:1`, `PredictBallY` stays a single-bounce closed-form routine (`~70 B` total), fits cleanly inside `$F583..$F5FF` (`$F583..$F5C9` with `zoneSlopeTbl` at `$F583` -> still fits in `$F5xx` page with zero page crossings!), and preserves `AI_PREDICT_X_MIN = 72`.

---

## 6. Technical Budget & Alignment Risks

1. **RAM (`97 / 128 B`):** **`+0 B` RAM!** `ball_slope` already holds `0, 1, 2` (`SLOPE_DIAG`, `SLOPE_FLAT`, `SLOPE_STEEP`), and `1.5:1` reuses `ball_suby`.
2. **Overscan (`ApplyBallRebound` in `$F500`):** Adding `zoneSlopeTbl` (`19 B`) replaces the `LDA #SLOPE_DIAG / #SLOPE_FLAT` branch with `LDA zoneSlopeTbl,X` (`+16 B` net in `$F5xx`, **`+2` cycles** -> worst `SCORE_KO + rebound` moves `K+439 -> K+441 <= K+456`, **`15` cycles of margin still left**, `OVERSCAN_LOOP_COUNT = 4` unchanged!).
3. **ROM Alignment (`$F500` & `$F600` & `$FA00`):**
   - Page `$F500` (`ApplyBallRebound` + `zoneTbl` + `zoneSlopeTbl` + updated `PredictBallY`): `112 + 19 + 19 + 70 = 220 B <= 256 B` (**fits completely inside `$F500..$F5FF` with `36 B` free!** Zero page crossings!).
   - **Critical catch before `$F500`:** Only **`16 B`** of slack exist between `newActiveTbl` (`$F4E0..$F4EF`) and `ApplyBallRebound` (`$F500`). Generalizing `UpdateBall` for `SLOPE_STEEP` (`~+30..40 B`) will either:
     - **Option 1 (`+0 B` ROM):** Delegate `UpdateBall`'s vertical step helper (`ComputeBallStepY`) via `JSR` into the **`123 B` free slack** after `PosObject` (`$F985..$FA00`), keeping total ROM at **`2576 / 4096 B` (`+0 B`)**.
     - **Option 2 (`+256 B` ROM):** Keep `UpdateBall` contiguous and let `ApplyBallRebound` bump to `$F600` (`2832 / 4096 B`, `69.1%`, `1264 B` still free).
4. **2P VBLANK (`4566` cycles, `+298` margin):** `SLOPE_DIAG` path adds `0` cycles; `SLOPE_STEEP` path adds `~12..20` cycles before `PositionPlayers` (`587` vs `608` scanline boundary -> `+0` cycles if `<= 21 c`, or at worst `+76 c` = `+222` margin, strictly `262` scanlines).

---

## 7. Reproducible Gameplay Experiments (`study_19a.py`)

### Single-Shot Steep-Slope Matrix (`264` shots per candidate: `hits ∈ {0,6,9,12}`, `P1Y ∈ {10,83,156}`, `11` rows)

| Candidate | Bounce Distribution (`0 / 1 / 2+`) | Physically Impossible (`1.5` sl/f) | Updated AI Saves (Phys. Possible) | Avoidable AI Misses | Centered AI Saves (`hits=0..12`, `0` imp.) |
| --- | --- | ---: | ---: | ---: | ---: |
| **`1.5:1`** | **`3.3% / 96.7% / 0.0%`** | `35/264` (`13.3%`) | **`182/229` (`79.5%`)** (`100%` at `hits=0`, `~70%` at `hits=3..12`) | `47` (`20.5%`) | **`55/88` (`62.5%`)** |
| `2.0:1` | `0.0% / 70.7% / 29.3%` | `36/264` (`13.6%`) | `162/228` (`71.1%`) (`71%` even at `hits=0`) | `66` (`28.9%`) | `43/88` (`48.9%`) |
| `3.0:1` | `0.0% / 7.2% / 92.8%` | `31/264` (`11.7%`) | `186/233` (`79.8%`) (requires multi-bounce loop) | `47` (`20.2%`) | `66/88` (`75.0%`) |

### Multi-Rebound Rallies (`36` rallies, aiming P0 mixing extreme/mid/flat vs updated AI `x >= 72`)

| Configuration | P0 Wins | P1 Wins | Avg Rally Hits | Short Rallies (`<= 3` hits) | Assessment |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline 3-zone (`1.0:1`) | `19/36` (`52.8%`) | `15` | `10.4` | `0/36` (`0%`) | Balanced, limited bank-shot variety |
| **5-zone `3/4/5/4/3` (`1.5:1`)** | `32/36` (`88.9%`*) | `3` | **`7.4`** | **`5/36` (`13.9%`)** | **Healthy rallies, crisp single-bounce bank shots** |
| 5-zone `3/4/5/4/3` (`2.0:1`) | `33/36` (`91.7%`*) | `3` | `5.3` | **`17/36` (`47.2%`)** | **Too many premature `<= 3`-hit blowouts** |
| 5-zone `3/4/5/4/3` (`3.0:1`) | `26/36` (`72.2%`*) | `10` | `7.2` | `8/36` (`22.2%`) | Pinball double-bounces + choppy `6` sl/f visuals |

*\*Note: the simulated P0 bot has 0-frame reaction and 100% precision hitting exact 3-row edges (`u=1/17`). A human player on an Atari joystick faces genuine edge-miss risk when attempting 3-row extreme shots, making real-world win rates substantially more balanced.*

---

## 8. Final Recommendation for Round 19B

**Adopt 5-Zone Contact Division `3 / 4 / 5 / 4 / 3` (`0..2`, `3..6`, `7..11`, `12..15`, `16..18`) with `SLOPE_STEEP = 2` (`1.5:1` ratio) and updated single-bounce `PredictBallY`.**

### Summary Specification & Pseudocode

- **Constants (`src/constants.inc`):** `SLOPE_STEEP = 2` (1.5:1), `ZONE_EXT_TOP_MAX = 2`, `ZONE_MID_TOP_MAX = 6`, `ZONE_CENTER_MAX = 11`, `ZONE_MID_BOT_MAX = 15`.
- **Tables (`src/main.asm`, page `$F5xx`):**
  - `zoneTbl` (19 B): `DIR_UP` × 7 (`0..6`), `0` × 5 (`7..11`), `DIR_DOWN` × 7 (`12..18`).
  - `zoneSlopeTbl` (19 B): `SLOPE_STEEP` × 3 (`0..2`), `SLOPE_DIAG` × 4 (`3..6`), `SLOPE_FLAT` × 5 (`7..11`), `SLOPE_DIAG` × 4 (`12..15`), `SLOPE_STEEP` × 3 (`16..18`).
- **Affected routines:** `ApplyBallRebound` (`+2` cycles, `+16 B`), `UpdateBall` (generalized `step_y ∈ {1, 2, 3}` + mirror reflection), `PredictBallY` (`+12 B`, `+10` cycles for `SLOPE_STEEP`: `dy = dx + (dx >> 1)`). Zero changes to `KernelLoop`, `Position*`, `BuildEvents`, `UpdatePlayers`, `UpdateMissiles`, or `OVERSCAN_LOOP_COUNT = 4`.

```text
ApplyBallRebound (on valid rebound, u in 0..18):
    ball_suby = 0
    if zoneTbl[u] != 0: ball_dy = zoneTbl[u]
    ball_slope = zoneSlopeTbl[u]            ; 0=DIAG, 1=FLAT, 2=STEEP

UpdateBall (vertical step, X = carry_x in {0,1}, Y = clamped ball_hits):
    if ball_slope == SLOPE_DIAG:
        step_y = 1 + X                      ; 1 or 2 (exact 1.00:1)
    else if ball_slope == SLOPE_FLAT:
        ball_suby += ballFracFlatTbl[Y]
        if Carry == 0: return
        step_y = 1                          ; exact 0.25:1
    else:                                   ; SLOPE_STEEP (1.50:1)
        if X == 1:
            step_y = 3                      ; exact 1.5 * 2
        else:
            ball_suby += $80
            step_y = 1 + Carry              ; 1 or 2 (exact 1.5 * 1)
    apply vertical step_y with exact mirror reflection at BALL_Y_MIN (0) & BALL_Y_MAX (183)

PredictBallY (when ball_dx == DIR_RIGHT and ball_x >= 72):
    dx = max(0, 138 - ball_x)
    if ball_slope == SLOPE_DIAG:   dy = dx
    elif ball_slope == SLOPE_FLAT: dy = dx >> 2
    else:                          dy = dx + (dx >> 1)   ; max 99 < 183 (single bounce!)
    project & mirror off 0 / 183 (unchanged mod-256 formula)
```

### Round 19B Test Strategy & Success Criteria

- **Tests (`tests/test_extreme_rebounds.py`):** all 19 `u` values (`0..18`) on P0 and P1 for exact symmetry and 5-zone mapping; exact `1.50:1` vertical rates across all 5 speed tiers (`1.50, 1.875, 2.25, 2.625, 3.00`); exact mirror wall reflections for `step_y = 3` at `y = 0, 1, 2` and `y = 181, 182, 183`; updated `PredictBallY` direct 560-point grid for `SLOPE_STEEP` (`<= 1` sl error vs `UpdateBall`); Overscan timing check (`<= K+456` on `SCORE_KO + rebound`); 262-scanline stress across 1P/2P/DUEL/SCORE; no paddle tunneling across all speeds & zones.
- **Hard limits:** `ROM <= 4096 B` (`2576 B` with helper in `$F985` slack, or `2832 B` inline), `RAM == 97 / 128 B` (`+0 B`), `Kernel == 54/76`, `Overscan == 4` loops (`<= 445` c), `Frame == 262` scanlines (`19912` c).
