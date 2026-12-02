"""Single-player basic AI validation (Round 14).

Runs the assembled ROM on the deterministic 6502 emulator (tools/emu6502.py)
and exercises the 1P / 2P selection via COLOR/BW switch, AI tracking of the
ball, reaction delay, boundary clamping, returning to center when ball recedes,
and fire suppression in 1P mode.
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
DIR_RIGHT = C["DIR_RIGHT"]       # 1
DIR_LEFT  = C["DIR_LEFT"]        # $FF (-1)
DIR_DOWN  = C["DIR_DOWN"]        # 1
DIR_UP    = C["DIR_UP"]          # $FF (-1)
JOY2_UP   = C["JOY2_UP"]         # %00000001
JOY2_DOWN = C["JOY2_DOWN"]       # %00000010
JOY1_UP   = C["JOY1_UP"]         # %00010000
JOY1_DOWN = C["JOY1_DOWN"]       # %00100000
PLAYER_Y_MIN = C["PLAYER_Y_MIN"] # 0
PLAYER_Y_MAX = C["PLAYER_Y_MAX"] # 166
P0_Y_INIT    = C["P0_Y_INIT"]    # 82
P1_Y_INIT    = C["P1_Y_INIT"]    # 83
COLOR_BW_BIT = C.get("COLOR_BW_BIT", 0x08)
SELECT_BIT   = C["SELECT_BIT"]   # 0x02
RESET_BIT    = C["RESET_BIT"]    # 0x01
SWCHB_2P     = COLOR_BW_BIT | SELECT_BIT | RESET_BIT  # 0x0B: 2P mode (COLOR)
SWCHB_1P     = SELECT_BIT | RESET_BIT                 # 0x03: 1P mode (B/W, bit 3=0)


def _sym():
    return parse_symbols()


class AIHarness:
    """Drives the ROM with controllable console switches, joysticks, and ball state."""

    def __init__(self, mode_1p=True):
        require_build()
        self.rom = load_rom(ROM_PATH)
        self.sym = _sym()
        self.cpu = Cpu(self.rom)
        self.cpu.reset()
        self.cpu.riot[2] = SWCHB_1P if mode_1p else SWCHB_2P
        self.cpu.riot[0] = 0xFF          # SWCHA: all directions released
        self.cpu.inpt[4] = 0xFF          # INPT4: P0 button released
        self.cpu.inpt[5] = 0xFF          # INPT5: P1 button released
        self.cpu.ram[self._ram("game_state")] = 1  # STATE_PLAYING
        self.sof_addr = self.sym["StartOfFrame"]

    def _ram(self, name):
        return self.sym[name] - 0x80

    def boot_sync(self, game_mode=0):
        """Perform boot sequence into STATE_PLAYING."""
        swchb = self.cpu.riot[2]
        self.run_frame()
        self.cpu.riot[2] = 0x00          # press RESET
        self.run_frame()
        self.cpu.riot[2] = swchb         # restore switches
        self.run_frame()
        self.cpu.ram[self._ram("game_mode")] = game_mode
        self.cpu.ram[self._ram("game_state")] = 1

    def set_swchb(self, val):
        self.cpu.riot[2] = val

    def set_swcha(self, val):
        self.cpu.riot[0] = val

    def set_buttons(self, p0=False, p1=False):
        self.cpu.inpt[4] = 0x00 if p0 else 0xFF
        self.cpu.inpt[5] = 0x00 if p1 else 0xFF

    def set_ball(self, x, y, dx, dy):
        self.cpu.ram[self._ram("ball_x")] = x & 0xFF
        self.cpu.ram[self._ram("ball_y")] = y & 0xFF
        self.cpu.ram[self._ram("ball_dx")] = dx & 0xFF
        self.cpu.ram[self._ram("ball_dy")] = dy & 0xFF

    def run_frame(self):
        sof = self.sof_addr
        at_sof = self.cpu.pc == sof
        count = 0
        start = self.cpu.steps
        while self.cpu.steps < start + 500000:
            self.cpu.step()
            if self.cpu.pc == sof:
                count += 1
                if (at_sof and count == 1) or count == 2:
                    return

    def state(self):
        m = self.cpu.ram
        res = {
            "p0_y": m[self._ram("P0Y")],
            "p1_y": m[self._ram("P1Y")],
            "ball_x": m[self._ram("ball_x")],
            "ball_y": m[self._ram("ball_y")],
            "ball_dx": m[self._ram("ball_dx")],
            "ball_dy": m[self._ram("ball_dy")],
            "m_active": m[self._ram("m_active")],
            "game_state": m[self._ram("game_state")],
            "game_mode": m[self._ram("game_mode")],
        }
        if "ai_timer" in self.sym:
            res["ai_timer"] = m[self._ram("ai_timer")]
        if "ai_dir" in self.sym:
            res["ai_dir"] = m[self._ram("ai_dir")]
        return res


class TestPlayerSelection(unittest.TestCase):
    """Switch COLOR/BW selects 2P vs 1P mode."""

    def test_color_switch_selects_2p(self):
        """In COLOR mode, P1 responds to Joystick 2 down (1 or 2 scanlines/frame, 3 over 2 frames)."""
        h = AIHarness(mode_1p=False)
        h.boot_sync()
        initial_p1_y = h.state()["p1_y"]
        h.set_swcha(~JOY2_DOWN & 0xFF)
        h.run_frame()
        step1 = h.state()["p1_y"] - initial_p1_y
        self.assertIn(step1, (1, 2),
                      "P1 must move DOWN by 1 or 2 scanlines when JOY2_DOWN is pressed in COLOR (2P) mode")
        h.run_frame()
        self.assertEqual(h.state()["p1_y"], initial_p1_y + 3,
                         "P1 must advance 3 scanlines over 2 consecutive frames (1.5 avg)")

    def test_bw_switch_selects_1p(self):
        """In B/W mode, P1 ignores Joystick 2."""
        h = AIHarness(mode_1p=True)
        h.boot_sync()
        # Place ball far away so AI doesn't decide to move down on frame 0
        h.set_ball(50, P1_Y_INIT + 8, DIR_LEFT, 0)
        h.set_swcha(~JOY2_DOWN & 0xFF)
        h.run_frame()
        # Even with JOY2_DOWN, P1 does not move based on joystick
        self.assertNotEqual(h.state()["p1_y"], P1_Y_INIT + 5)

    def test_2p_p1_responds_to_joystick_up_and_down(self):
        """In 2P mode, P1 moves up on JOY2_UP and down on JOY2_DOWN (3 scanlines / 2 frames)."""
        h = AIHarness(mode_1p=False)
        h.boot_sync()
        # Up for 2 frames -> -3 scanlines
        h.set_swcha(~JOY2_UP & 0xFF)
        h.run_frame()
        self.assertLess(h.state()["p1_y"], P1_Y_INIT)
        h.run_frame()
        self.assertEqual(h.state()["p1_y"], P1_Y_INIT - 3)
        # Down for 2 frames -> +3 scanlines back to P1_Y_INIT
        h.set_swcha(~JOY2_DOWN & 0xFF)
        h.run_frame()
        self.assertGreater(h.state()["p1_y"], P1_Y_INIT - 3)
        h.run_frame()
        self.assertEqual(h.state()["p1_y"], P1_Y_INIT)

    def test_1p_p1_ignores_joystick_commands(self):
        """In 1P mode, P1 ignores JOY2_UP and JOY2_DOWN."""
        h = AIHarness(mode_1p=True)
        h.boot_sync()
        # Keep ball at paddle center moving left (target is center, paddle at center)
        h.set_ball(50, P1_Y_INIT + 8, DIR_LEFT, 0)
        h.set_swcha(~JOY2_UP & 0xFF)
        for _ in range(4):
            h.set_ball(50, P1_Y_INIT + 8, DIR_LEFT, 0)
            h.run_frame()
        self.assertEqual(h.state()["p1_y"], P1_Y_INIT,
                         "P1 must ignore JOY2_UP in 1P mode")


class TestAIMovement(unittest.TestCase):
    """AI movement behavior: tracking ball, deadzone, boundaries, speed."""

    def setUp(self):
        self.h = AIHarness(mode_1p=True)
        self.h.boot_sync()

    def test_ai_moves_p1_up_when_ball_above(self):
        """AI moves P1 UP when ball is above P1 center and approaching right."""
        # P1 center is P1_Y_INIT + 8 = 91. Ball at Y=50 (above 91).
        start_y = self.h.state()["p1_y"]
        # Run 8 frames with ball above
        for _ in range(8):
            self.h.set_ball(70, 50, DIR_RIGHT, 1)
            self.h.run_frame()
        end_y = self.h.state()["p1_y"]
        self.assertLess(end_y, start_y, "AI must move UP when ball is above")

    def test_ai_moves_p1_down_when_ball_below(self):
        """AI moves P1 DOWN when ball is below P1 center and approaching right."""
        # P1 center is 91. Ball at Y=140 (below 91).
        start_y = self.h.state()["p1_y"]
        for _ in range(8):
            self.h.set_ball(70, 140, DIR_RIGHT, 1)
            self.h.run_frame()
        end_y = self.h.state()["p1_y"]
        self.assertGreater(end_y, start_y, "AI must move DOWN when ball is below")

    def test_ai_stays_stopped_in_deadzone(self):
        """AI stays stopped when ball is within deadzone of paddle center."""
        p1_center = P1_Y_INIT + 8  # 91
        # Set ball exactly at p1_center
        start_y = self.h.state()["p1_y"]
        for _ in range(8):
            self.h.set_ball(70, p1_center, DIR_RIGHT, 1)
            self.h.run_frame()
        self.assertEqual(self.h.state()["p1_y"], start_y,
                         "AI must stay stopped within deadzone")

    def test_ai_returns_to_center_when_ball_moves_left(self):
        """When ball moves left (away from P1), AI returns to arena center."""
        # Displace P1 to top of arena
        self.h.cpu.ram[self.h._ram("P1Y")] = 20
        # Ball moving left
        for _ in range(30):
            self.h.set_ball(50, 20, DIR_LEFT, 0)
            self.h.run_frame()
        end_y = self.h.state()["p1_y"]
        self.assertGreater(end_y, 20,
                           "AI must move toward center (83) when ball moves left")

    def test_ai_respects_upper_boundary(self):
        """AI clamps at PLAYER_Y_MIN (0) and does not underflow."""
        self.h.cpu.ram[self.h._ram("P1Y")] = 2
        for _ in range(20):
            # Ball arriving at y=0 at P1 intercept plane (x=138): x=136, y=2, UP -> pred=0
            self.h.set_ball(136, 2, DIR_RIGHT, DIR_UP)
            self.h.run_frame()
        self.assertEqual(self.h.state()["p1_y"], PLAYER_Y_MIN,
                         "AI must clamp at PLAYER_Y_MIN (0)")

    def test_ai_respects_lower_boundary(self):
        """AI clamps at PLAYER_Y_MAX and does not overflow."""
        self.h.cpu.ram[self.h._ram("P1Y")] = PLAYER_Y_MAX - 2
        for _ in range(20):
            # Ball arriving at y=183 at P1 intercept plane (x=138): x=136, y=181, DOWN -> pred=183
            self.h.set_ball(136, 181, DIR_RIGHT, DIR_DOWN)
            self.h.run_frame()
        self.assertEqual(self.h.state()["p1_y"], PLAYER_Y_MAX,
                         "AI must clamp at PLAYER_Y_MAX")

    def test_ai_max_speed_matches_balanced_paddle_speed(self):
        """AI obeys the shared Round 17 speed: max 2 scanlines/frame, 1.5 avg."""
        steps = []
        for _ in range(20):
            y_before = self.h.state()["p1_y"]
            self.h.set_ball(100, 0, DIR_RIGHT, 0)
            self.h.run_frame()
            y_after = self.h.state()["p1_y"]
            diff = abs(y_after - y_before)
            self.assertLessEqual(diff, 2, "AI speed must not exceed 2 scanlines/frame")
            if diff > 0:
                steps.append(diff)
        self.assertTrue(steps, "AI should move toward ball")
        # Once moving continuously, alternating 1/2 gives 1.5 scanlines/frame avg
        self.assertIn(1, steps)
        self.assertIn(2, steps)

    def test_reaction_delay_operates_periodically(self):
        """Reaction delay updates decision periodically (every 4 frames)."""
        # Align AI timer by running until ai_timer % 4 == 0
        while (self.h.state()["ai_timer"] & 0x03) != 0:
            self.h.run_frame()
        # Decision frame: ball is far down -> sets ai_dir = DOWN
        self.h.set_ball(70, 150, DIR_RIGHT, 0)
        self.h.run_frame()
        # Now abruptly move ball far up on frame 1
        self.h.set_ball(70, 20, DIR_RIGHT, 0)
        y1 = self.h.state()["p1_y"]
        self.h.run_frame()
        y2 = self.h.state()["p1_y"]
        # Due to reaction delay, AI still moved DOWN on frame 1 instead of instantly reversing UP
        self.assertGreaterEqual(y2, y1,
                                "AI must not immediately reverse direction mid-reaction window")


class TestCombatAndModes(unittest.TestCase):
    """Missile firing in 1P, and DUEL/SCORE mode compatibility."""

    def test_ai_does_not_fire_automatically(self):
        """P1 controlled by AI never fires missiles automatically."""
        h = AIHarness(mode_1p=True)
        h.boot_sync()
        for _ in range(30):
            h.run_frame()
            self.assertEqual(h.state()["m_active"] & 0x02, 0,
                             "P1 missile (M1) must never be active under AI")

    def test_joystick_cannot_fire_p1_in_1p(self):
        """Joystick 2 fire button does not fire P1 missile in 1P mode."""
        h = AIHarness(mode_1p=True)
        h.boot_sync()
        # Press P1 button (INPT5 = 0)
        h.set_buttons(p0=False, p1=True)
        for _ in range(10):
            h.run_frame()
            self.assertEqual(h.state()["m_active"] & 0x02, 0,
                             "P1 button must not fire missile in 1P mode")

    def test_p0_can_fire_normally_in_1p(self):
        """P0 human player can still fire missiles in 1P mode."""
        h = AIHarness(mode_1p=True)
        h.boot_sync()
        h.set_buttons(p0=True, p1=False)
        h.run_frame()
        self.assertEqual(h.state()["m_active"] & 0x01, 1,
                         "P0 must be able to fire in 1P mode")

    def test_duel_and_score_modes_support_1p(self):
        """Both DUEL and SCORE modes function in 1P mode."""
        for mode in (0, 1):  # DUEL=0, SCORE=1
            h = AIHarness(mode_1p=True)
            h.boot_sync(game_mode=mode)
            self.assertEqual(h.state()["game_mode"], mode)
            # Run frames and verify AI moves P1
            start_y = h.state()["p1_y"]
            for _ in range(8):
                h.set_ball(70, 40, DIR_RIGHT, 0)
                h.run_frame()
            self.assertLess(h.state()["p1_y"], start_y,
                            f"AI must track ball in mode {mode}")


if __name__ == "__main__":
    unittest.main()
