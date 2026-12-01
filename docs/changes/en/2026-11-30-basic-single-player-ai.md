# Change: Basic Single-Player AI (Round 14)

## Objective

Implement the initial single-player (1P) mode for Wizard Duel, where P0 is
controlled by the human player via Joystick 1 and P1 is controlled by a
defensive computer AI.

Wizard Duel remains primarily a two-player game:
- 2P remains the default mode when the console switch is on COLOR.
- 1P is an alternative option activated via the B/W console switch.
- The AI functions seamlessly in both DUEL and SCORE modes.
- This round focuses strictly on 1P/2P selection and basic defensive movement.
- Automatic firing, missile dodging, and advanced ball trajectory prediction are intentionally out of scope.

## Added

- `COLOR_BW_BIT` (`%00001000`, bit 3 of `SWCHB`) and `SWCHB_DEFAULT` in `constants.inc`
- AI constants in `constants.inc`:
  - `AI_DEADZONE = 2` (scanlines of tolerance around paddle center)
  - `AI_PADDLE_CENTER_OFFSET = 8` (paddle center = `P1Y + 8`)
  - `AI_REACTION_MASK = %00000011` (evaluates direction every 4 frames)
  - `AI_DIR_NONE = 0`, `AI_DIR_UP = 1`, `AI_DIR_DOWN = 2`
- RAM variables in `main.asm` VARS segment:
  - `ai_timer DS 1` (frame counter for reaction delay cadence)
  - `ai_dir DS 1` (latched direction for multi-frame reaction commitment)
- Routine `UpdateAI`:
  - Evaluates ball vs paddle center every 4 frames (reaction latency).
  - Tracks `ball_y` when the ball travels right toward P1 (`ball_dx == DIR_RIGHT`).
  - Returns toward the vertical center (`P1_Y_INIT + 8 = 91`) when the ball recedes left (`ball_dx == DIR_LEFT`).
  - Implements an unsigned distance check that prevents 8-bit signed overflow across the full 185-scanline arena.
  - Applies a +-2 scanline deadzone to prevent jitter.
  - Clamps strictly to `[PLAYER_Y_MIN, PLAYER_Y_MAX]` and never exceeds human player speed (at most 1 scanline per frame).
- 1P/2P selection in `UpdatePlayers`:
  - COLOR (bit 3 = 1): P1 reads Joystick 2 (`JOY2_UP` / `JOY2_DOWN`).
  - B/W (bit 3 = 0): P1 ignores Joystick 2 and executes `UpdateAI`.
- 1P fire suppression in `UpdateMissiles`:
  - In 1P mode (B/W), P1 fire button (`INPT5`) is masked out. P1 never fires, neither via human controller nor AI.
- `ResetRally` clears `ai_timer` and `ai_dir` to ensure fresh AI state on every rally start.
- Test suite `tests/test_ai.py` (16 unit tests covering player selection, AI tracking, deadzone, boundaries, speed limits, reaction delay, fire suppression, and DUEL/SCORE compatibility).

## Changed

- `tests/test_missile_fire.py`: updated test harness to initialize console switches with COLOR bit (`0x0B`) for 2P mode tests.
- `tests/test_collision.py`: updated test harness to initialize console switches with COLOR bit (`0x0B`) for 2P mode tests.
- `tests/test_memory.py`: updated expected RAM usage to 93 bytes ($80-$DC).
- `tests/test_ball.py`: updated expected RAM usage to 93 bytes.
- `tests/test_rom.py`: added `UpdateAI`, `ai_timer`, and `ai_dir` to required symbols list.
- `tests/test_build.py`: handled Windows GUI-subsystem Stella stdout piping quirk in `test_rominfo_reports_expected_format`.

## Technical Reasoning

### Console Switch COLOR/BW for 1P/2P Selection

On the Atari 2600 console, `SWCHB` ($0282) bit 3 maps to the physical Color/B&W switch:
- In position **COLOR**: switch is open; pull-up keeps bit 3 = 1.
- In position **B/W**: switch connects to ground; bit 3 = 0.

By inspecting `swchb_cur & COLOR_BW_BIT` during VBLANK:
- No persistent RAM mode variable is needed for player count; the physical switch state directly dictates the mode.
- 2P mode is naturally active when the switch is in COLOR (default for all color TVs).
- 1P mode is instantly engaged when switched to B/W.
- Colors of paddles, ball, and background remain unchanged (we do not modify `COLUP0`, `COLUP1`, or `COLUPF` based on this switch).

### Unsigned Arena Distance Arithmetic

In an 185-scanline visible kernel, computing `ball_y - P1_CENTER` using signed two's complement arithmetic can produce values from `-174` to `+175`. Because 8-bit signed integers only represent `-128..+127`, extreme cases (such as ball at row 0 and P1 at row 166) overflow/underflow, causing negative differences to appear positive and flipping AI direction.

To avoid this, `UpdateAI` performs an unsigned magnitude comparison:
1. Compare `P1_CENTER` against `target` using `CMP`.
2. If `P1_CENTER > target`, target is above: compute unsigned distance `P1_CENTER - target`.
3. If `target > P1_CENTER`, target is below: compute unsigned distance `target - P1_CENTER`.
4. If distance $\le$ `AI_DEADZONE` (2 scanlines), direction is `AI_DIR_NONE`.
5. If distance $>$ `AI_DEADZONE`, direction is set to `AI_DIR_UP` or `AI_DIR_DOWN`.

This prevents any possibility of overflow across all coordinate extremes.

### Reaction Delay Cadence

To avoid a robotic AI that tracks every single scanline instantaneously, `UpdateAI` increments `ai_timer` each frame and only re-evaluates direction when `ai_timer & AI_REACTION_MASK == 0` (every 4 frames, ~66 ms). In intermediate frames, the AI commits to its existing direction, creating natural human-like reaction latency.

## Timing Impact

Before (PR #13 / main):
- Frame scanlines: 262
- Kernel worst case: 54 / 76 cycles (slack: 22 cycles)
- VBLANK worst work: 2620 cycles
- VBLANK margin: 2244 cycles
- Overscan WSYNC loop: 5

After (Round 14):
- Frame scanlines: 262 (unchanged)
- Kernel worst case: 54 / 76 cycles (unchanged)
- VBLANK worst work: 2665 cycles (+45 cycles worst case)
- VBLANK margin: 2199 cycles (wide margin remaining)
- Overscan WSYNC loop: 5 (unchanged)

The display kernel and overscan were untouched. The added ~45 cycles run entirely during VBLANK, comfortably within the >2000-cycle safety margin.

## Memory Impact

Before:
- ROM used: 2320 bytes / 4096 (56.6%)
- RAM used: 91 bytes / 128 (71.1%)

After:
- ROM used: 2576 bytes / 4096 (62.9%, +256 bytes)
- RAM used: 93 bytes / 128 (72.7%, +2 bytes: `ai_timer`, `ai_dir`)
- RAM remaining: 35 bytes free (well under the 112-byte project budget)

## Tests

- 324 automated unit tests executed across the test suite (`python tools/test.py`):
  - 16 new tests in `tests/test_ai.py` (ALL PASS)
  - Regression comparison (`python tools/regression.py`): ALL HARD GATES PASS
  - ROM limit <= 4096: PASS (2576 bytes)
  - RAM limit <= 128: PASS (93 bytes)
  - Scanlines per frame == 262: PASS

## Known Limitations

- The AI does not fire missiles in this round (defensive movement only).
- The AI does not dodge incoming missiles from P0.
- The AI does not predict ball bounce angles off top/bottom walls.

## Next Logical Steps

- Add offensive AI capability (firing missiles when P0 is in horizontal alignment).
- Add missile avoidance heuristics.
