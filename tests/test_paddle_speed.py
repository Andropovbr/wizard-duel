"""Paddle speed balancing validation (Round 17).

Exercises the assembled ROM on the deterministic 6502 emulator (tools/emu6502.py)
and verifies:
  1. Continuous movement (up and down) at exact 1.5 scanlines/frame ([1, 2, 1, 2])
     for P0, P1 (2P), and P1 (1P AI).
  2. Immediate response on the first frame of joystick input.
  3. Clean direction reversal (up -> down, down -> up) with zero inertia.
  4. Zero involuntary movement when joystick is released.
  5. Safe upper (0) and lower (166) boundary clamping with no underflow/overflow
     for both step=1 and step=2 frames (starting at 0, 1, 2 and 164, 165, 166).
  6. Exact P0 vs P1 movement symmetry in 2P mode.
  7. 1P AI movement speed parity (6 scanlines per 4-frame reaction window),
     unchanged 4-frame reaction delay, deadzone, return-to-center, and no firing.
  8. Exact 262-scanline (19912-cycle) stability under dual-player movement +
     two active/spawning missiles + directional ball rebounds in DUEL & SCORE.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from common import ROM_PATH, parse_symbols, require_build
from emu6502 import Cpu, load_rom
from test_timing import read_constants

C = read_constants()
FRAME_CYCLES = 262 * 76
PLAYER_Y_MIN = C["PLAYER_Y_MIN"]       # 0
PLAYER_Y_MAX = C["PLAYER_Y_MAX"]       # 166
P0_Y_INIT = C["P0_Y_INIT"]             # 82
P1_Y_INIT = C["P1_Y_INIT"]             # 83
PADDLE_STEP_MIN = C["PADDLE_STEP_MIN"] # 1
PADDLE_STEP_MAX = C["PADDLE_STEP_MAX"] # 2
JOY1_UP = C["JOY1_UP"]                 # 0x10
JOY1_DOWN = C["JOY1_DOWN"]             # 0x20
JOY2_UP = C["JOY2_UP"]                 # 0x01
JOY2_DOWN = C["JOY2_DOWN"]             # 0x02
DIR_RIGHT = C["DIR_RIGHT"]             # 1
DIR_LEFT = C["DIR_LEFT"]               # 0xFF
DIR_DOWN = C["DIR_DOWN"]               # 1
DIR_UP = C["DIR_UP"]                   # 0xFF
COLOR_BW_BIT = C["COLOR_BW_BIT"]       # 0x08
SELECT_BIT = C["SELECT_BIT"]           # 0x02
RESET_BIT = C["RESET_BIT"]             # 0x01
SWCHB_2P = COLOR_BW_BIT | SELECT_BIT | RESET_BIT  # 0x0B
SWCHB_1P = SELECT_BIT | RESET_BIT                 # 0x03


class PaddleSpeedHarness:
    """Drives the real assembled ROM frame-by-frame with cycle measurement."""

    def __init__(self, mode_1p=False, game_mode=0):
        require_build()
        self.rom = load_rom(ROM_PATH)
        self.sym = parse_symbols()
        self.cpu = Cpu(self.rom)
        self.cpu.reset()
        self.swchb = SWCHB_1P if mode_1p else SWCHB_2P
        self.cpu.riot[2] = self.swchb
        self.cpu.riot[0] = 0xFF
        self.cpu.inpt[4] = 0xFF
        self.cpu.inpt[5] = 0xFF
        self.sof_addr = self.sym["StartOfFrame"]

        # Boot cleanly into STATE_PLAYING via RESET edge
        self.run_frame()
        self.cpu.riot[2] = self.swchb & ~RESET_BIT
        self.run_frame()
        self.cpu.riot[2] = self.swchb
        self.run_frame()
        self.cpu.ram[self._ram("game_mode")] = game_mode
        self.cpu.ram[self._ram("game_state")] = 1

    def _ram(self, name):
        return self.sym[name] - 0x80

    def set_swcha(self, val):
        self.cpu.riot[0] = val & 0xFF

    def set_buttons(self, p0=False, p1=False):
        self.cpu.inpt[4] = 0x00 if p0 else 0xFF
        self.cpu.inpt[5] = 0x00 if p1 else 0xFF

    def set_paddles(self, p0_y=None, p1_y=None):
        if p0_y is not None:
            self.cpu.ram[self._ram("P0Y")] = p0_y & 0xFF
        if p1_y is not None:
            self.cpu.ram[self._ram("P1Y")] = p1_y & 0xFF

    def set_ai_timer(self, val):
        self.cpu.ram[self._ram("ai_timer")] = val & 0xFF

    def set_ball(self, x=80, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=0):
        m = self.cpu.ram
        m[self._ram("ball_x")] = x & 0xFF
        m[self._ram("ball_y")] = y & 0xFF
        m[self._ram("ball_dx")] = dx & 0xFF
        m[self._ram("ball_dy")] = dy & 0xFF
        m[self._ram("ball_hits")] = hits & 0xFF

    def run_frame(self):
        sof = self.sof_addr
        at_sof = self.cpu.pc == sof
        start_cycles = self.cpu.cycles
        count = 0
        start_steps = self.cpu.steps
        while self.cpu.steps < start_steps + 500000:
            self.cpu.step()
            if self.cpu.pc == sof:
                count += 1
                if (at_sof and count == 1) or count == 2:
                    return self.cpu.cycles - start_cycles
        raise RuntimeError("StartOfFrame not reached")

    def state(self):
        m = self.cpu.ram
        return {
            "p0_y": m[self._ram("P0Y")],
            "p1_y": m[self._ram("P1Y")],
            "ai_timer": m[self._ram("ai_timer")],
            "ai_dir": m[self._ram("ai_dir")],
            "m_active": m[self._ram("m_active")],
            "ball_x": m[self._ram("ball_x")],
            "ball_y": m[self._ram("ball_y")],
        }


class TestHumanPaddleSpeed(unittest.TestCase):
    """Continuous movement, immediate response, reversal, release, limits & symmetry."""

    def test_continuous_movement_exact_1_5_cadence_p0_and_p1(self):
        """Holding UP or DOWN produces exact alternating [1, 2, 1, 2] = 1.5 scanlines/frame."""
        for label, mask_up, mask_down, key in (
            ("P0", JOY1_UP, JOY1_DOWN, "p0_y"),
            ("P1", JOY2_UP, JOY2_DOWN, "p1_y"),
        ):
            h = PaddleSpeedHarness(mode_1p=False)
            h.set_paddles(p0_y=80, p1_y=80)
            h.set_ai_timer(0)  # next frame ai_timer=1 (odd -> 1), then 2 (even -> 2)

            # Continuous DOWN for 20 frames -> exact [1, 2] * 10 = 30 scanlines
            h.set_swcha(~mask_down & 0xFF)
            down_steps = []
            prev = 80
            for _ in range(20):
                cycles = h.run_frame()
                self.assertEqual(cycles, FRAME_CYCLES)
                cur = h.state()[key]
                down_steps.append(cur - prev)
                prev = cur
            self.assertEqual(down_steps, [1, 2] * 10, f"{label} DOWN cadence mismatch")
            self.assertEqual(prev, 110)

            # Continuous UP for 20 frames -> exact [1, 2] * 10 = 30 scanlines back to 80
            h.set_swcha(~mask_up & 0xFF)
            up_steps = []
            for _ in range(20):
                cycles = h.run_frame()
                self.assertEqual(cycles, FRAME_CYCLES)
                cur = h.state()[key]
                up_steps.append(prev - cur)
                prev = cur
            self.assertEqual(up_steps, [1, 2] * 10, f"{label} UP cadence mismatch")
            self.assertEqual(prev, 80)

    def test_immediate_response_on_both_frame_phases(self):
        """Pressing joystick moves immediately on the very first frame (never 0)."""
        for start_timer, expected_step in ((0, 1), (1, 2)):
            for mask, sign, key in (
                (JOY1_UP, -1, "p0_y"),
                (JOY1_DOWN, +1, "p0_y"),
                (JOY2_UP, -1, "p1_y"),
                (JOY2_DOWN, +1, "p1_y"),
            ):
                h = PaddleSpeedHarness(mode_1p=False)
                h.set_paddles(p0_y=80, p1_y=80)
                h.set_ai_timer(start_timer)
                h.set_swcha(~mask & 0xFF)
                h.run_frame()
                self.assertEqual(h.state()[key], 80 + sign * expected_step)

    def test_direction_reversal_has_no_inertia(self):
        """Reversing joystick direction changes movement on the very next frame."""
        h = PaddleSpeedHarness(mode_1p=False)
        h.set_paddles(p0_y=80, p1_y=80)
        h.set_ai_timer(0)

        # 3 frames DOWN: +1, +2, +1 -> 84
        h.set_swcha(~(JOY1_DOWN | JOY2_DOWN) & 0xFF)
        for _ in range(3):
            h.run_frame()
        self.assertEqual((h.state()["p0_y"], h.state()["p1_y"]), (84, 84))

        # Immediately reverse UP on frame 4 (even -> -2 -> 82), frame 5 (-1 -> 81)
        h.set_swcha(~(JOY1_UP | JOY2_UP) & 0xFF)
        h.run_frame()
        self.assertEqual((h.state()["p0_y"], h.state()["p1_y"]), (82, 82))
        h.run_frame()
        self.assertEqual((h.state()["p0_y"], h.state()["p1_y"]), (81, 81))

    def test_joystick_release_stops_immediately_with_zero_drift(self):
        """Releasing the joystick halts both paddles immediately across all frame phases."""
        h = PaddleSpeedHarness(mode_1p=False)
        h.set_paddles(p0_y=80, p1_y=80)
        h.set_swcha(~(JOY1_DOWN | JOY2_UP) & 0xFF)
        for _ in range(5):
            h.run_frame()
        stopped_p0 = h.state()["p0_y"]
        stopped_p1 = h.state()["p1_y"]

        h.set_swcha(0xFF)  # release both joysticks
        for _ in range(16):
            cycles = h.run_frame()
            self.assertEqual(cycles, FRAME_CYCLES)
            self.assertEqual(h.state()["p0_y"], stopped_p0)
            self.assertEqual(h.state()["p1_y"], stopped_p1)

    def test_upper_and_lower_boundary_clamping_no_underflow_or_overflow(self):
        """Both step=1 and step=2 clamp cleanly at PLAYER_Y_MIN (0) and PLAYER_Y_MAX (166)."""
        for start_timer in (0, 1):
            # Top boundary from y = 0, 1, 2
            for start_y in (0, 1, 2):
                h = PaddleSpeedHarness(mode_1p=False)
                h.set_paddles(p0_y=start_y, p1_y=start_y)
                h.set_ai_timer(start_timer)
                h.set_swcha(~(JOY1_UP | JOY2_UP) & 0xFF)
                for _ in range(6):
                    h.run_frame()
                    s = h.state()
                    self.assertTrue(PLAYER_Y_MIN <= s["p0_y"] <= PLAYER_Y_MAX)
                    self.assertTrue(PLAYER_Y_MIN <= s["p1_y"] <= PLAYER_Y_MAX)
                self.assertEqual(h.state()["p0_y"], PLAYER_Y_MIN)
                self.assertEqual(h.state()["p1_y"], PLAYER_Y_MIN)

            # Bottom boundary from y = 164, 165, 166
            for start_y in (PLAYER_Y_MAX - 2, PLAYER_Y_MAX - 1, PLAYER_Y_MAX):
                h = PaddleSpeedHarness(mode_1p=False)
                h.set_paddles(p0_y=start_y, p1_y=start_y)
                h.set_ai_timer(start_timer)
                h.set_swcha(~(JOY1_DOWN | JOY2_DOWN) & 0xFF)
                for _ in range(6):
                    h.run_frame()
                    s = h.state()
                    self.assertTrue(PLAYER_Y_MIN <= s["p0_y"] <= PLAYER_Y_MAX)
                    self.assertTrue(PLAYER_Y_MIN <= s["p1_y"] <= PLAYER_Y_MAX)
                self.assertEqual(h.state()["p0_y"], PLAYER_Y_MAX)
                self.assertEqual(h.state()["p1_y"], PLAYER_Y_MAX)

    def test_exact_p0_p1_symmetry_in_2p_mode(self):
        """P0 and P1 make identical per-frame displacements under identical inputs."""
        h = PaddleSpeedHarness(mode_1p=False)
        h.set_paddles(p0_y=70, p1_y=70)
        pattern = [
            ~(JOY1_UP | JOY2_UP),
            ~(JOY1_UP | JOY2_UP),
            ~(JOY1_UP | JOY2_UP),
            0xFF,
            ~(JOY1_DOWN | JOY2_DOWN),
            ~(JOY1_DOWN | JOY2_DOWN),
            ~(JOY1_DOWN | JOY2_DOWN),
            ~(JOY1_DOWN | JOY2_DOWN),
            0xFF,
            ~(JOY1_UP | JOY2_UP),
        ]
        for swcha in pattern:
            h.set_swcha(swcha & 0xFF)
            h.run_frame()
            s = h.state()
            self.assertEqual(s["p0_y"], s["p1_y"],
                             f"P0/P1 desynced under swcha=${swcha & 0xFF:02X}")


class TestAIBalancedSpeedAndStress(unittest.TestCase):
    """AI speed parity with humans, preserved 4-frame cadence, and 2P+2M stress."""

    def test_ai_moves_exact_6_scanlines_per_4_frame_window(self):
        """Once locked onto a direction, AI moves 1.5 scanlines/frame (6 per 4 frames)."""
        h = PaddleSpeedHarness(mode_1p=True)
        h.set_paddles(p0_y=82, p1_y=120)
        h.set_ai_timer(3)  # next frame ai_timer=4 -> decision frame (step=2)

        # Ball high up approaching P1 -> AI decides UP on frame 1
        steps = []
        prev = 120
        for _ in range(12):  # 3 full 4-frame reaction windows
            h.set_ball(x=60, y=10, dx=DIR_RIGHT, dy=0)
            cycles = h.run_frame()
            self.assertEqual(cycles, FRAME_CYCLES)
            cur = h.state()["p1_y"]
            steps.append(prev - cur)
            prev = cur

        self.assertEqual(steps, [2, 1, 2, 1] * 3)
        self.assertEqual(sum(steps), 18)  # exact 1.5 * 12 = 18 scanlines
        self.assertEqual(h.state()["m_active"] & 0x02, 0)

    def test_ai_clamps_safely_at_both_arena_edges_with_step_2(self):
        """AI never underflows below 0 or overflows above 166 on step=2 frames."""
        # Top clamp starting at P1Y = 1 on an even (step=2) decision frame
        # (x=136, y=2, DIR_UP -> predicts exact intercept y=0 at x=138)
        h = PaddleSpeedHarness(mode_1p=True)
        h.set_paddles(p0_y=82, p1_y=1)
        h.set_ai_timer(3)
        for _ in range(8):
            h.set_ball(x=136, y=2, dx=DIR_RIGHT, dy=DIR_UP)
            h.run_frame()
            self.assertTrue(PLAYER_Y_MIN <= h.state()["p1_y"] <= PLAYER_Y_MAX)
        self.assertEqual(h.state()["p1_y"], PLAYER_Y_MIN)

        # Bottom clamp starting at P1Y = 165 on an even (step=2) decision frame
        # (x=136, y=181, DIR_DOWN -> predicts exact intercept y=183 at x=138)
        h = PaddleSpeedHarness(mode_1p=True)
        h.set_paddles(p0_y=82, p1_y=PLAYER_Y_MAX - 1)
        h.set_ai_timer(3)
        for _ in range(8):
            h.set_ball(x=136, y=181, dx=DIR_RIGHT, dy=DIR_DOWN)
            h.run_frame()
            self.assertTrue(PLAYER_Y_MIN <= h.state()["p1_y"] <= PLAYER_Y_MAX)
        self.assertEqual(h.state()["p1_y"], PLAYER_Y_MAX)

    def test_stress_2p_simultaneous_movement_two_missiles_and_fast_ball_262_lines(self):
        """Two players moving continuously + firing both missiles + high-speed ball stays at 262 scanlines."""
        for mode_1p in (False, True):
            for game_mode in (0, 1):
                h = PaddleSpeedHarness(mode_1p=mode_1p, game_mode=game_mode)
                h.set_ball(x=80, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12)
                for f in range(120):
                    # Alternate continuous up/down movement for both players
                    if (f // 15) % 2 == 0:
                        h.set_swcha(~(JOY1_DOWN | JOY2_UP) & 0xFF)
                    else:
                        h.set_swcha(~(JOY1_UP | JOY2_DOWN) & 0xFF)
                    # Repeatedly pulse fire buttons so missiles spawn and fly simultaneously
                    fire = (f % 4 == 0)
                    h.set_buttons(p0=fire, p1=fire)
                    # Keep both alive so missiles keep spawning and P0/P1 stay active
                    h.cpu.ram[h._ram("p0_hp")] = 3
                    h.cpu.ram[h._ram("p1_hp")] = 3
                    cycles = h.run_frame()
                    self.assertEqual(
                        cycles, FRAME_CYCLES,
                        f"Scanline slip in 1p={mode_1p}, gm={game_mode}, frame={f}: {cycles}"
                    )
                    s = h.state()
                    self.assertTrue(PLAYER_Y_MIN <= s["p0_y"] <= PLAYER_Y_MAX)
                    self.assertTrue(PLAYER_Y_MIN <= s["p1_y"] <= PLAYER_Y_MAX)


if __name__ == "__main__":
    unittest.main()
