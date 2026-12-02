# Change: Paddle Vertical Speed Balancing (Round 17)

## Objective

Increase the vertical movement speed of human paddles (P0, P1) and the 1P AI
from `1.0` to a deterministic **`1.5` scanlines/frame** average so players and
the AI can reasonably defend diagonal ball trajectories (which reach up to `2.0`
scanlines/frame vertically under Round 15/16B progressive speed) without making
defense infallible, without adding RAM, and without regressing ROM, VBLANK,
Overscan, or 262-scanline stability.

## Added

- `src/constants.inc`:
  - `PADDLE_STEP_MIN = 1` (odd gameplay frames, `ai_timer` bit 0 == 1)
  - `PADDLE_STEP_MAX = 2` (even gameplay frames, `ai_timer` bit 0 == 0)
- `tests/test_paddle_speed.py`: 9 automated tests driving the assembled ROM on
  `tools/emu6502.py`, verifying exact `[1, 2, 1, 2]` cadence (`1.5` avg) for
  P0 and P1, immediate first-frame response on both phases, zero-inertia
  direction reversal, zero drift on joystick release, underflow/overflow-proof
  boundary clamping (`0..166`) on step-1 and step-2 frames, exact P0/P1
  symmetry, AI `6` scanlines per 4-frame reaction window, AI edge clamping, and
  262-scanline stability under 2P dual movement + 2 active/spawning missiles +
  high-speed ball stress in DUEL and SCORE.
- `docs/en/backlog.md` and `docs/pt-BR/backlog.md`: logged the future evolution
  note for **Extreme Rebounds (5-Zone Paddle Contact Expansion)** without
  implementing it in this round.

## Changed

- `src/main.asm` (`UpdatePlayers`, `UpdateAI`, `VARS` comments):
  - Moved `INC ai_timer` from `UpdateAI` to the top of `UpdatePlayers` so
    `ai_timer` increments once per gameplay frame in both 1P and 2P modes
    (preserving `UpdateAI`'s exact 4-frame reaction window `ai_timer & 3 == 0`).
  - Derived the shared per-frame step (`1` on odd frames, `2` on even frames,
    cadence `[1, 2, 1, 2]`, exact `1.5` scanlines/frame average) from `ai_timer`
    bit 0 using `EOR #1; LSR; LDA #PADDLE_STEP_MIN; ADC #0` and stored it in
    VBLANK-only scratch byte `evRow` (**zero extra RAM**).
  - Sampled `SWCHA` once into `Y` (saving 10 cycles vs 4 port reads) and kept
    P0/P1 movement inline with `SEC; SBC evRow; BCS` (clamp `0`) and
    `CLC; ADC evRow; CMP #PLAYER_Y_MAX; BCC` (clamp `166`).
  - Updated `UpdateAI`'s `.doMoveUp` / `.doMoveDown` to use the exact same
    `evRow` step and boundary clamping, leaving decision cadence (4 frames),
    `AI_DEADZONE`, target tracking (no trajectory prediction), return-to-center,
    and fire suppression completely unchanged.
- `tests/test_ai.py` and `tests/test_ball_speed.py`: updated 4 prior-round
  assertions that explicitly hardcoded `1 px/frame` (`test_color_switch_selects_2p`,
  `test_2p_p1_responds_to_joystick_up_and_down`,
  `test_ai_max_speed_is_one_pixel_per_frame` ->
  `test_ai_max_speed_matches_balanced_paddle_speed`, and
  `test_2p_controls_unchanged_during_accelerated_duel`) to reflect the new
  Round 17 `1.5` scanlines/frame specification.
- `docs/en/architecture.md`, `docs/pt-BR/arquitetura.md`,
  `docs/benchmarks/latest.md`, and `docs/benchmarks/history.csv` updated.

## Technical Reasoning

### Zero-RAM Design: Alternating Frame Phase vs. Fractional Accumulator

Adding dedicated per-paddle fractional accumulators (`p0_suby`, `p1_suby`) or a
packed toggle byte would cost `1..2` bytes of RIOT RAM and extra reset/update
bookkeeping. Reusing bit 0 of the existing `ai_timer` byte (moved to the top of
`UpdatePlayers`) achieves:

1. **Zero extra RAM** (`97 / 128` bytes unchanged).
2. **Zero extra reset state** (`ResetRally` already clears `ai_timer = 0`).
3. **Exact `1.50` scanlines/frame** (`[1, 2, 1, 2]`, matching `ballFracTbl`
   level 2's cadence): every 2 consecutive held frames move exactly `3`
   scanlines, and every 4-frame AI reaction window moves exactly `6` scanlines.
4. **Strict P0 / P1 / AI symmetry:** on any gameplay frame, P0, P1, and AI
   share the exact same step (`1` or `2`).
5. **Immediate response & zero drift:** every held frame moves at least `1`
   scanline (never `0`), and releasing the joystick immediately stops movement.

### Preserving VBLANK Margin & Zero ROM Growth

An initial implementation using shared `JSR MovePaddleUp` / `JSR MovePaddleDown`
helpers added `~55` cycles before `PositionPlayers`, crossing a 76-cycle
scanline boundary by just `18` cycles (`626` vs `608`) and shifting
`vblank_gameplay_work` from `4566` to `4642` (`+76` cycles, margin `298 -> 222`).

By caching `SWCHA` once into `Y` and keeping the movement checks inline in
`UpdatePlayers` (using zero-page `LDA P0Y` / `LDA P1Y` instead of `JSR`/`RTS`
and `zp,X`), worst-case `UpdatePlayers` dropped by `42` cycles (`136 -> 94`),
bringing `PositionPlayers` back under the scanline boundary (`584 <= 608`) and
restoring **`vblank_gameplay_work = 4566` cycles (`+298` margin, zero
regression)**. All added code (~`+55` bytes) fit inside the existing `64`-byte
`ALIGN 256` slack before `ApplyBallRebound` (`$F500`), keeping **ROM usage at
exactly `2576 / 4096` bytes (`+0` bytes)**.

### 1P AI Balance Analysis (Invincibility Assessment)

Measured directly on the assembled ROM (`tools/emu6502.py`, `MODE_SCORE`,
no modifications to `UpdateAI` decision logic):

| Ball speed (`ball_hits`) | `vx` / `SLOPE_DIAG vy` | Centered AI (`P1Y=83`, 56 shots) | Varied AI start (`P1Y ∈ {10,83,156}`, 30 DIAG / 30 FLAT) |
| --- | --- | ---: | ---: |
| `0` | `1.00 px/f` / `1.00 sl/f` | `0 / 56` (`0.0%`) | DIAG `0/30` (`0.0%`), FLAT `0/30` (`0.0%`) |
| `3` | `1.25 px/f` / `1.25 sl/f` | `0 / 56` (`0.0%`) | DIAG `2/30` (`6.7%`), FLAT `0/30` (`0.0%`) |
| `6` | `1.50 px/f` / `1.50 sl/f` | `0 / 56` (`0.0%`) | DIAG `4/30` (`13.3%`), FLAT `4/30` (`13.3%`) |
| `9` | `1.75 px/f` / `1.75 sl/f` | **`24 / 56` (`42.9%`)** | DIAG **`21/30` (`70.0%`)**, FLAT `6/30` (`20.0%`) |
| `12` | `2.00 px/f` / `2.00 sl/f` | **`24 / 56` (`42.9%`)** | DIAG **`25/30` (`83.3%`)**, FLAT `8/30` (`26.7%`) |

**Conclusion:**
- The 1P AI is **not** invincible: once a rally accelerates (`ball_hits >= 3`
  when displaced, and strongly at `ball_hits >= 9..12` where `SLOPE_DIAG`
  reaches `1.75..2.00` scanlines/frame > `1.50`), the 4-frame reaction delay
  and lack of trajectory prediction allow directional shots to beat the AI
  reliably (`42.9%` from center, up to `83.3%` when displaced).
- **Identified balance nuance (documented without modifying AI difficulty this
  round):** at the slowest opening tier (`ball_hits = 0..2`, `1.00 px/frame`),
  `1.50` scanlines/frame allows the AI to reach virtually all standard `1.00:1`
  and `0.25:1` shots, meaning players must sustain a few rebounds (or use
  missile pressure in DUEL/SCORE) to break through. Future exploration of
  **5-zone extreme edge rebounds** (logged in `docs/en/backlog.md`) could
  provide skillful early-rally bank shots if desired later.

### Rejected Approaches

- **Shared `JSR MovePaddleUp` / `JSR MovePaddleDown` subroutines:** Tested and
  worked functionally with zero RAM growth, but the `24`-cycle `JSR`/`RTS`
  overhead in 2P dual movement crossed the pre-`PositionPlayers` scanline
  boundary (`+76` cycles VBLANK). Replaced with inline movement and single
  `SWCHA` read to keep `+0` VBLANK regression.
- **Per-paddle fractional accumulator bytes (`p0_suby`, `p1_suby`):** Rejected
  because reusing `ai_timer` bit 0 achieves the same deterministic `1.5`
  scanlines/frame cadence with zero extra RAM and guaranteed frame-locked
  P0/P1/AI symmetry.

## Timing Impact

Before (Round 16B, `4c4b73f`):
- Frame scanlines: `262 / 262`
- Kernel worst / slack: `54 / 76` cycles (`22` slack)
- VBLANK menu work: `2420` cycles
- VBLANK gameplay worst work: `4566` cycles (`2p_high_x_2missiles`, margin `+298`)
- Overscan loop / worst pre-loop: `4` / `439` cycles

After (Round 17):
- Frame scanlines: **`262 / 262`** (unchanged)
- Kernel worst / slack: **`54 / 76` cycles (`22` slack)** (unchanged)
- VBLANK menu work: **`2420` cycles** (unchanged)
- VBLANK gameplay worst work: **`4566` cycles** (`2p_high_x_2missiles`, margin **`+298`**, unchanged)
- Overscan loop / worst pre-loop: **`4` / `439` cycles** (unchanged)

## Memory Impact

Before:
- ROM used: `2576 / 4096` bytes (`1520` available, `62.9%`)
- RAM used: `97 / 128` bytes (`31` available HW, `15` below `112`-byte budget)

After:
- ROM used: **`2576 / 4096` bytes (`+0` bytes; absorbed into existing `ALIGN 256` slack)**
- RAM used: **`97 / 128` bytes (`+0` bytes; reused `ai_timer` bit 0 and VBLANK scratch `evRow`)**

## Tests

- `python tools/build.py --clean`: PASS (`2576 / 4096` bytes ROM).
- `python tools/test.py`: **371 tests ran, 0 failures, 5 skipped** (POSIX-only mocks on Windows), including 9 new tests in `tests/test_paddle_speed.py`.
- `python tools/benchmark.py --json`: PASS (`gameplay_scanlines = 262`, `vblank_gameplay_work = 4566`, `vblank_margin = 298`, `overscan_worst = 439`).
- `python tools/regression.py --json`: PASS (`Hard limits: all PASS`).
- `stella -rominfo build/wizard-duel.bin`: PASS (`rc: 0`).

## Known Limitations & Stella Manual Validation Checklist

- **Interactive Stella GUI playtest not run in headless CLI session:** manual
  playtesting in Stella is required to evaluate subjective control feel and
  match pacing:
  1. Launch `stella build/wizard-duel.bin` with scanline overlay (`Alt+L`) and
     confirm steady `262 (NTSC)` across menu, 1P, 2P, DUEL, and SCORE.
  2. Test P0 and P1 vertical movement in 2P (`COLOR`): confirm smooth,
     noticeably snappier `1.5` scanlines/frame tracking, immediate response on
     tap/reversal, instant stop on release, and crisp clamping at top/bottom.
  3. Test chasing fast diagonal shots (`ball_hits >= 6`) with both P0 and P1:
     confirm diagonals are now defendable with good anticipation without feeling
     effortless at maximum speed (`2.00 px/frame`).
  4. Switch `COLOR/BW` to **1P (B/W)**: play rallies in DUEL and SCORE to verify
     the AI tracks smoothly at the same speed as P0, still delays reactions
     every 4 frames, does not fire, and can be beaten once rallies accelerate
     or when displaced across corners.
  5. Stress-test simultaneous P0 + P1 continuous movement while firing both
     missiles rapidly; confirm zero screen shake or scanline drift.

## Next Logical Steps

- Gather Stella playtest feedback on `1.5` scanlines/frame feel and 1P rally
  pacing.
- Optionally study **Extreme Rebounds (5 paddle contact zones)** recorded in
  `docs/en/backlog.md` for tactical bank shots off the top and bottom walls.
