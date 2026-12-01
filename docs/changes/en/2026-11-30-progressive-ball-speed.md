# Change: Progressive Ball Speed (Round 15)

## Objective

Implement deterministic progressive horizontal acceleration of the ball based on
accumulated valid paddle rebounds during a rally, making rallies gradually
faster and allowing skilled human play to beat the defensive 1P AI without
altering the display kernel, AI, missiles, or HUD.

## Added

- `BALL_HITS_MAX = 12` constant in `constants.inc`
- RAM variables in `main.asm` VARS segment:
  - `ball_hits DS 1` (valid paddle rebounds accumulated in the rally, 0..12)
  - `ball_subx DS 1` (8-bit subpixel fractional accumulator, 0..255)
- `ballFracTbl` in `main.asm`: 13-byte lookup table mapping `ball_hits` to
  per-frame 1/256-pixel increments (`$00`, `$40`, `$80`, `$C0`) or `$FF` sentinel
  for maximum speed:
  - `0..2` hits: `+$00/frame` -> `1.00 px/frame` (`[1, 1, 1, 1]`)
  - `3..5` hits: `+$40/frame` -> `1.25 px/frame` (`[1, 1, 1, 2]`)
  - `6..8` hits: `+$80/frame` -> `1.50 px/frame` (`[1, 2, 1, 2]`)
  - `9..11` hits: `+$C0/frame` -> `1.75 px/frame` (`[1, 2, 2, 2]`)
  - `12+` hits: `$FF` sentinel -> `2.00 px/frame` (`[2, 2, 2, 2]`)
- `reboundIncTbl` in `main.asm`: 8-byte parallel table to `reboundTbl` returning
  `1` only when a paddle contact reverses `ball_dx`, and `0` otherwise.
- `tests/test_ball_speed.py` (17 unit and multi-rally trajectory tests covering
  all 18 requirements).

## Changed

- `UpdateBall` (`src/main.asm`):
  - Computes 1 vs 2 px horizontal step via Carry from `ballFracTbl[ball_hits] + ball_subx`
    (or direct Carry=1 at `ball_hits == 12`).
  - Clamps horizontal motion strictly to `[BALL_X_MIN, BALL_X_MAX]` (`[0, 159]`)
    so a 2-px step near the edge never overshoots 159 or wraps below 0,
    preserving DUEL bounces, SCORE goal detection, and `PositionBall` validity.
  - Vertical speed remains unchanged (1 scanline/frame).
- `ApplyBallRebound` (`src/main.asm`):
  - Adds `reboundIncTbl,Y` to `ball_hits` and clamps to `BALL_HITS_MAX` (12),
    counting only contacts that actually reverse `ball_dx` (ignoring persistent
    consecutive-frame overlaps, wrong-side contacts, walls, DUEL edge bounces,
    and goals/KOs).
- `OverscanWait` (`src/main.asm`):
  - Removed the 4 `NOP` instructions (8 cycles) to offset the +16..18 cycles
    added in `ApplyBallRebound`, keeping the first overscan WSYNC write centered
    in `(K+304, K+380]`.
- `ResetRally` (`src/main.asm`):
  - Clears `ball_hits` and `ball_subx` on every rally reset (SCORE goals, SCORE
    KOs, and `InitGame` match starts in both DUEL and SCORE).
- `tests/test_ball.py`: extended `Mini6502` opcode support (`TAY`, `LDA abs,Y`,
  `SEC`, `SBC #imm`, `ADC #imm`, `AND #imm`, `BCC`, `BCS`, fixed `cmp_imm` Carry
  clearing) and updated RAM assertion to 95 bytes.
- `tests/test_memory.py`: updated RAM assertion to 95 bytes (`$80-$DE`).
- `tests/test_rom.py`: added `ball_hits`, `ball_subx`, `ballFracTbl`, and
  `reboundIncTbl` to symbol checks.
- `docs/en/architecture.md` and `docs/pt-BR/arquitetura.md`: documented Round 15.

## Technical Reasoning

### Why `step_x <= 2` Never Tunnels Past Paddles

Both paddles render `PADDLE_BITS = %00111100`, which is 4 color clocks wide
(`18..21` for P0, `138..141` for P1), while `BALL_WIDTH = 1` pixel. At the
maximum step of `2 px/frame`, the ball spends at least 2 frames inside a
paddle's horizontal span, making horizontal tunneling mathematically impossible.

### Carry-Based Subpixel Accumulator & VBLANK Margin

An initial table-driven 4-frame phase design (`ballLevelTbl` + `ballStepTbl` +
`tempSwap`) added ~78 cycles in `UpdateBall`, pushing the worst-case 2P stress
VBLANK (`p0=82, p1=83, by=90` with both missiles active in `BuildEvents`) to
5178 cycles, slipping past the `TIM64T = 77` deadline (~5148 cycles) to 263
scanlines. Replacing that with the Carry-based `ball_subx` accumulator
(`ADC #1` / `SBC #1`/`#2` using Carry directly) reduced `UpdateBall` to
~35-39 cycles in the speed/move block and brought the same 2P stress case down
to 5102 cycles, keeping every frame locked at 262 scanlines.

### Rebound Counting Without Latch Artifacts

Because `ApplyBallRebound` already indexes `reboundTbl` by
`(old_dx_slot * 4 + contact_flags)`, the parallel `reboundIncTbl` emits `1`
exclusively for `(RIGHT, P1)`, `(RIGHT, both)`, and `(LEFT, P0)`. Any
consecutive-frame overlap where the ball is already moving away (`(LEFT, P1)` or
`(RIGHT, P0)`) produces `0`, preventing multi-frame contact inflation. Wall
bounces and DUEL edge bounces occur in `UpdateBall` and never touch `ball_hits`.

### Overscan Cycle Alignment

Adding 16..18 cycles to `ApplyBallRebound` (total body 43..45 cycles) and
removing the 8-cycle `NOP` padding in `OverscanWait` shifts the first overscan
WSYNC write to `K+320..K+369` across all DUEL/SCORE/KO paths on both `emu6502`
and real 6502, comfortably inside `(K+304, K+380]` with >= 11 cycles margin on
both sides.

## Timing Impact

Before (PR #14):
- Frame scanlines: 262
- Kernel worst case: 54 / 76 cycles (slack: 22 cycles)
- VBLANK benchmark (menu): 2620 cycles (margin 2244)
- Overscan WSYNC loop: 5 (first WSYNC at K+313..K+357)

After (Round 15):
- Frame scanlines: 262 (unchanged)
- Kernel worst case: 54 / 76 cycles (unchanged)
- VBLANK benchmark (menu): 2620 cycles (unchanged; `STATE_PLAYING` worst stress measured at 5102 cycles, within VBLANK deadline)
- Overscan WSYNC loop: 5 (first WSYNC at K+320..K+369 inside `(K+304, K+380]`)

## Memory Impact

Before:
- ROM used: 2576 bytes / 4096 (62.9%)
- RAM used: 93 bytes / 128 (72.7%)

After:
- ROM used: 2576 bytes / 4096 (62.9%, fits within existing page-alignment padding before `$FA00`)
- RAM used: 95 bytes / 128 (74.2%, +2 bytes: `ball_hits`, `ball_subx`)
- RAM remaining: 33 bytes free (17 bytes below the 112-byte project budget)

## Tests

- Full validation suite (`python tools/test.py`):
  - 17 new tests in `tests/test_ball_speed.py` covering all 18 requirements
  - 341 total tests executed, 0 failures, 5 skipped (POSIX-only probe mocks on Windows)
  - Quality gates: ROM <= 4096 (PASS), RAM <= 128 (PASS), 262 scanlines (PASS)
- Regression comparison (`python tools/regression.py`):
  - All hard limits PASS.

## Known Limitations

- **Horizontal-only acceleration:** Because `ball_dy` remains constant at
  1 scanline/frame while horizontal speed doubles to 2.00 px/frame, high-speed
  trajectories become shallower (`dy/dx = 0.5` instead of `1.0`), reducing the
  vertical distance covered per crossing. A future round can propose
  proportional vertical acceleration or paddle-zone reflection angles to preserve
  steeper diagonals at max speed.
- **No Stella visual capture in headless environment:** Visual smoothness in the
  Stella GUI must be verified manually by following the Stella checklist.
