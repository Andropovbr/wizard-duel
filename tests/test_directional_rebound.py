"""Directional ball rebound validation (Round 16B).

Exercises the assembled ROM on the deterministic 6502 emulator (tools/emu6502.py)
and verifies all three paddle-zone trajectories, fractional and coupled vertical
speeds, mirror wall reflections, P0/P1 symmetry, persistent/wrong-side contact
handling, rally resets, DUEL/SCORE + 1P/2P compatibility, PositionBall validity,
and 262-scanline timing stability across all stress scenarios.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from common import ROM_PATH, parse_symbols, require_build
from emu6502 import Cpu, load_rom
from test_positioning import PositioningModel
from test_timing import read_constants

C = read_constants()
BALL_X_MIN = C["BALL_X_MIN"]         # 0
BALL_X_MAX = C["BALL_X_MAX"]         # 159
BALL_Y_MIN = C["BALL_Y_MIN"]         # 0
BALL_Y_MAX = C["BALL_Y_MAX"]         # 183
BALL_X_INIT = C["BALL_X_INIT"]       # 78
BALL_Y_INIT = C["BALL_Y_INIT"]       # 95
BALL_HEIGHT = C["BALL_HEIGHT"]       # 2
BALL_HITS_MAX = C["BALL_HITS_MAX"]   # 12
PLAYER_HEIGHT = C["PLAYER_HEIGHT"]   # 18
PLAYER_Y_MIN = C["PLAYER_Y_MIN"]     # 0
PLAYER_Y_MAX = C["PLAYER_Y_MAX"]     # 166
PLAYER1_X = C["PLAYER1_X"]           # 16 (lit pixels 18..21)
PLAYER2_X = C["PLAYER2_X"]           # 136 (lit pixels 138..141)
DIR_RIGHT = C["DIR_RIGHT"]           # 1
DIR_LEFT = C["DIR_LEFT"]             # $FF
DIR_DOWN = C["DIR_DOWN"]             # 1
DIR_UP = C["DIR_UP"]                 # $FF
SLOPE_DIAG = C["SLOPE_DIAG"]         # 0
SLOPE_FLAT = C["SLOPE_FLAT"]         # 1
SWCHB_2P = C["COLOR_BW_BIT"] | C["SELECT_BIT"] | C["RESET_BIT"]
SWCHB_1P = C["SELECT_BIT"] | C["RESET_BIT"]
FRAME_CYCLES = 262 * 76              # 19912

P0_LIT_MIN = PLAYER1_X + 2           # 18
P0_LIT_MAX = PLAYER1_X + 5           # 21
P1_LIT_MIN = PLAYER2_X + 2           # 138
P1_LIT_MAX = PLAYER2_X + 5           # 141


class DirectionalHarness:
    """Drives full frames of the assembled ROM with optional TIA pixel-overlap
    latch modeling based on actual rendered positions."""

    def __init__(self, mode_1p=False, game_mode=0):
        require_build()
        self.rom = load_rom(ROM_PATH)
        self.sym = parse_symbols()
        self.cpu = Cpu(self.rom)
        self.cpu.reset()
        self.swchb_base = SWCHB_1P if mode_1p else SWCHB_2P
        self.cpu.riot[2] = self.swchb_base
        self.cpu.riot[0] = 0xFF
        self.cpu.inpt[4] = 0xFF
        self.cpu.inpt[5] = 0xFF
        self.sof = self.sym["StartOfFrame"]
        self.kernel = self.sym["KernelLoop"]
        self.boot_sync(game_mode=game_mode)

    def _ram(self, name):
        return self.sym[name] - 0x80

    def boot_sync(self, game_mode=0):
        self.cpu.riot[2] = self.swchb_base
        self.run_frame()
        self.cpu.riot[2] = 0x00  # press RESET
        self.run_frame()
        self.cpu.riot[2] = self.swchb_base
        self.run_frame()
        self.cpu.ram[self._ram("game_mode")] = game_mode
        self.cpu.ram[self._ram("game_state")] = 1  # STATE_PLAYING

    def set_ball(self, x=None, y=None, dx=None, dy=None,
                 hits=None, subx=None, slope=None, suby=None):
        m = self.cpu.ram
        if x is not None:
            m[self._ram("ball_x")] = x & 0xFF
        if y is not None:
            m[self._ram("ball_y")] = y & 0xFF
        if dx is not None:
            m[self._ram("ball_dx")] = dx & 0xFF
        if dy is not None:
            m[self._ram("ball_dy")] = dy & 0xFF
        if hits is not None:
            m[self._ram("ball_hits")] = hits & 0xFF
        if subx is not None:
            m[self._ram("ball_subx")] = subx & 0xFF
        if slope is not None:
            m[self._ram("ball_slope")] = slope & 0xFF
        if suby is not None:
            m[self._ram("ball_suby")] = suby & 0xFF

    def set_paddles(self, p0_y=None, p1_y=None):
        m = self.cpu.ram
        if p0_y is not None:
            m[self._ram("P0Y")] = p0_y & 0xFF
        if p1_y is not None:
            m[self._ram("P1Y")] = p1_y & 0xFF

    def set_collisions(self, ball_p0=False, ball_p1=False, m0_p1=False, m1_p0=False):
        if ball_p0:
            self.cpu.cxp0fb |= 0x40
        if ball_p1:
            self.cpu.cxp1fb |= 0x40
        if m0_p1:
            self.cpu.cxm0p |= 0x80
        if m1_p0:
            self.cpu.cxm1p |= 0x80

    def _inject_geometry_collisions(self):
        s = self.state()
        bx = s["ball_x"]
        by0, by1 = s["ball_y"], s["ball_y"] + BALL_HEIGHT - 1
        if s["p0_hp"] > 0 and P0_LIT_MIN <= bx <= P0_LIT_MAX:
            py0, py1 = s["p0_y"], s["p0_y"] + PLAYER_HEIGHT - 1
            if not (by1 < py0 or by0 > py1):
                self.cpu.cxp0fb |= 0x40
        if s["p1_hp"] > 0 and P1_LIT_MIN <= bx <= P1_LIT_MAX:
            py0, py1 = s["p1_y"], s["p1_y"] + PLAYER_HEIGHT - 1
            if not (by1 < py0 or by0 > py1):
                self.cpu.cxp1fb |= 0x40

    def run_frame(self, simulate_geometry=False):
        start = self.cpu.cycles
        start_steps = self.cpu.steps
        at_sof = self.cpu.pc == self.sof
        count = 0
        injected = False
        while self.cpu.steps < start_steps + 500_000:
            if simulate_geometry and not injected and self.cpu.pc == self.kernel:
                self._inject_geometry_collisions()
                injected = True
            self.cpu.step()
            if self.cpu.pc == self.sof:
                count += 1
                if (at_sof and count == 1) or count == 2:
                    return self.cpu.cycles - start
        raise AssertionError("frame did not terminate")

    def state(self):
        m = self.cpu.ram
        return {
            "ball_x": m[self._ram("ball_x")],
            "ball_y": m[self._ram("ball_y")],
            "ball_dx": m[self._ram("ball_dx")],
            "ball_dy": m[self._ram("ball_dy")],
            "ball_hits": m[self._ram("ball_hits")],
            "ball_subx": m[self._ram("ball_subx")],
            "ball_slope": m[self._ram("ball_slope")],
            "ball_suby": m[self._ram("ball_suby")],
            "p0_y": m[self._ram("P0Y")],
            "p1_y": m[self._ram("P1Y")],
            "p0_hp": m[self._ram("p0_hp")],
            "p1_hp": m[self._ram("p1_hp")],
            "score_p0": m[self._ram("score_p0")],
            "score_p1": m[self._ram("score_p1")],
            "game_state": m[self._ram("game_state")],
            "game_mode": m[self._ram("game_mode")],
        }


class TestPaddleZonesAndSymmetry(unittest.TestCase):
    """Tests 1, 2, 3, 9: Top/center/bottom zones for P0 & P1, full u=0..18
    symmetry, and paddle-edge / clamped out-of-range contacts."""

    def _trigger_rebound(self, paddle, py, target_u, incoming_dy=DIR_DOWN, hits=0):
        """Position ball so that after frame's UpdateBall (step_y=1 for hits=0,
        SLOPE_DIAG) its rendered ball_y gives exact u = (ball_y + 1) - py."""
        h = DirectionalHarness(mode_1p=False, game_mode=0)
        h.set_paddles(p0_y=py, p1_y=py)
        rendered_by = py + target_u - 1
        # Set pre-UpdateBall ball_y so UpdateBall lands on rendered_by
        dy_step = 1 if incoming_dy == DIR_DOWN else -1
        pre_by = rendered_by - dy_step
        dx = DIR_LEFT if paddle == "P0" else DIR_RIGHT
        h.set_ball(x=80, y=pre_by, dx=dx, dy=incoming_dy,
                   hits=hits, subx=0, slope=SLOPE_DIAG, suby=0)
        h.set_collisions(ball_p0=(paddle == "P0"), ball_p1=(paddle == "P1"))
        cycles = h.run_frame()
        self.assertEqual(cycles, FRAME_CYCLES)
        s = h.state()
        self.assertEqual(s["ball_y"], rendered_by)
        return s

    def test_p0_top_center_bottom_zones(self):
        sl_steep = C["SLOPE_STEEP"]
        # Extreme top (u=1 -> SLOPE_STEEP) & intermediate top (u=4 -> SLOPE_DIAG)
        s = self._trigger_rebound("P0", py=80, target_u=1, incoming_dy=DIR_DOWN)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_RIGHT, DIR_UP, sl_steep))
        self.assertEqual(s["ball_hits"], 1)

        s = self._trigger_rebound("P0", py=80, target_u=4, incoming_dy=DIR_DOWN)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_RIGHT, DIR_UP, SLOPE_DIAG))

        # Center (u=9): flat, preserves incoming dy (test both UP and DOWN)
        for inc_dy in (DIR_UP, DIR_DOWN):
            s = self._trigger_rebound("P0", py=80, target_u=9, incoming_dy=inc_dy)
            self.assertEqual(s["ball_dx"], DIR_RIGHT)
            self.assertEqual(s["ball_dy"], inc_dy)
            self.assertEqual(s["ball_slope"], SLOPE_FLAT)
            self.assertEqual(s["ball_suby"], 0)

        # Intermediate bottom (u=14 -> SLOPE_DIAG) & extreme bottom (u=17 -> SLOPE_STEEP)
        s = self._trigger_rebound("P0", py=80, target_u=14, incoming_dy=DIR_UP)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_RIGHT, DIR_DOWN, SLOPE_DIAG))

        s = self._trigger_rebound("P0", py=80, target_u=17, incoming_dy=DIR_UP)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_RIGHT, DIR_DOWN, sl_steep))

    def test_p1_top_center_bottom_zones(self):
        sl_steep = C["SLOPE_STEEP"]
        s = self._trigger_rebound("P1", py=80, target_u=1, incoming_dy=DIR_DOWN)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_LEFT, DIR_UP, sl_steep))

        s = self._trigger_rebound("P1", py=80, target_u=4, incoming_dy=DIR_DOWN)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_LEFT, DIR_UP, SLOPE_DIAG))

        for inc_dy in (DIR_UP, DIR_DOWN):
            s = self._trigger_rebound("P1", py=80, target_u=9, incoming_dy=inc_dy)
            self.assertEqual(s["ball_dx"], DIR_LEFT)
            self.assertEqual(s["ball_dy"], inc_dy)
            self.assertEqual(s["ball_slope"], SLOPE_FLAT)

        s = self._trigger_rebound("P1", py=80, target_u=14, incoming_dy=DIR_UP)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_LEFT, DIR_DOWN, SLOPE_DIAG))

        s = self._trigger_rebound("P1", py=80, target_u=17, incoming_dy=DIR_UP)
        self.assertEqual((s["ball_dx"], s["ball_dy"], s["ball_slope"]), (DIR_LEFT, DIR_DOWN, sl_steep))

    def test_exact_p0_p1_symmetry_across_all_u_0_to_18(self):
        sl_steep = C["SLOPE_STEEP"]
        for u in range(0, 19):
            for inc_dy in (DIR_UP, DIR_DOWN):
                s0 = self._trigger_rebound("P0", py=70, target_u=u, incoming_dy=inc_dy)
                s1 = self._trigger_rebound("P1", py=70, target_u=u, incoming_dy=inc_dy)
                self.assertEqual(s0["ball_dy"], s1["ball_dy"], f"dy mismatch at u={u}")
                self.assertEqual(s0["ball_slope"], s1["ball_slope"], f"slope mismatch at u={u}")
                if u <= 2:
                    self.assertEqual((s0["ball_dy"], s0["ball_slope"]), (DIR_UP, sl_steep))
                elif u <= 6:
                    self.assertEqual((s0["ball_dy"], s0["ball_slope"]), (DIR_UP, SLOPE_DIAG))
                elif u <= 11:
                    self.assertEqual((s0["ball_dy"], s0["ball_slope"]), (inc_dy, SLOPE_FLAT))
                elif u <= 15:
                    self.assertEqual((s0["ball_dy"], s0["ball_slope"]), (DIR_DOWN, SLOPE_DIAG))
                else:
                    self.assertEqual((s0["ball_dy"], s0["ball_slope"]), (DIR_DOWN, sl_steep))

    def test_out_of_range_u_clamps_safely_without_signed_overflow(self):
        sl_steep = C["SLOPE_STEEP"]
        # Far above paddle (ball_y=0, py=166 -> u = -165 -> clamps to 0 -> UP/STEEP)
        h = DirectionalHarness()
        h.set_paddles(p0_y=PLAYER_Y_MAX, p1_y=PLAYER_Y_MAX)
        h.set_ball(x=80, y=1, dx=DIR_LEFT, dy=DIR_UP, slope=SLOPE_DIAG)
        h.set_collisions(ball_p0=True)
        h.run_frame()
        self.assertEqual((h.state()["ball_dy"], h.state()["ball_slope"]), (DIR_UP, sl_steep))

        # Far below paddle (ball_y=183, py=0 -> u = 184 (>127!) -> clamps to 18 -> DOWN/STEEP)
        h = DirectionalHarness()
        h.set_paddles(p0_y=PLAYER_Y_MIN, p1_y=PLAYER_Y_MIN)
        h.set_ball(x=80, y=182, dx=DIR_RIGHT, dy=DIR_DOWN, slope=SLOPE_DIAG)
        h.set_collisions(ball_p1=True)
        h.run_frame()
        self.assertEqual((h.state()["ball_dy"], h.state()["ball_slope"]), (DIR_DOWN, sl_steep))


class TestTrajectoriesAndFractionalSpeed(unittest.TestCase):
    """Tests 4, 5, 6, 7: Distinct multi-frame trajectories, initial & max speed,
    progressive acceleration, and deterministic fractional vertical movement."""

    def test_distinct_multi_frame_trajectories_from_same_start(self):
        # Run 32 frames from (x=40, y=90, dx=RIGHT) at initial and max speed
        for hits, expected_dx_total in ((0, 32), (12, 64)):
            end_y = {}
            for name, slope, dy in (
                ("diag_up", SLOPE_DIAG, DIR_UP),
                ("flat_down", SLOPE_FLAT, DIR_DOWN),
                ("diag_down", SLOPE_DIAG, DIR_DOWN),
            ):
                h = DirectionalHarness()
                h.set_ball(x=40, y=90, dx=DIR_RIGHT, dy=dy,
                           hits=hits, subx=0, slope=slope, suby=0)
                for _ in range(32):
                    h.run_frame()
                s = h.state()
                self.assertEqual(s["ball_x"], 40 + expected_dx_total)
                end_y[name] = s["ball_y"]
            # Distinct final vertical positions: diag_up << flat_down << diag_down
            self.assertLess(end_y["diag_up"], 90 - 20)
            self.assertGreater(end_y["flat_down"], 90)
            self.assertLess(end_y["flat_down"], end_y["diag_down"] - 20)
            self.assertEqual(end_y["diag_down"] - 90, expected_dx_total)
            self.assertEqual(90 - end_y["diag_up"], expected_dx_total)

    def test_slope_flat_fractional_rates_across_all_speed_tiers(self):
        # Expected vy = 0.25 * vx for all 5 speed tiers
        expected = [
            (0, 0.2500),
            (3, 0.3125),
            (6, 0.3750),
            (9, 0.4375),
            (12, 0.5000),
        ]
        for hits, avg_vy in expected:
            for dy in (DIR_DOWN, DIR_UP):
                h = DirectionalHarness()
                h.set_ball(x=40, y=90, dx=DIR_RIGHT, dy=dy,
                           hits=hits, subx=0, slope=SLOPE_FLAT, suby=0)
                steps = []
                prev_y = 90
                for _ in range(16):
                    h.run_frame()
                    cur_y = h.state()["ball_y"]
                    delta = (cur_y - prev_y) if dy == DIR_DOWN else (prev_y - cur_y)
                    self.assertIn(delta, (0, 1))
                    steps.append(delta)
                    prev_y = cur_y
                self.assertAlmostEqual(sum(steps) / len(steps), avg_vy, places=5,
                                       msg=f"hits={hits}, dy={dy}: steps={steps}")

    def test_slope_diag_vertical_matches_horizontal_across_all_tiers(self):
        for hits, avg in ((0, 1.00), (3, 1.25), (6, 1.50), (9, 1.75), (12, 2.00)):
            h = DirectionalHarness()
            h.set_ball(x=30, y=40, dx=DIR_RIGHT, dy=DIR_DOWN,
                       hits=hits, subx=0, slope=SLOPE_DIAG, suby=0)
            for _ in range(16):
                h.run_frame()
            s = h.state()
            self.assertEqual(s["ball_x"] - 30, round(16 * avg))
            self.assertEqual(s["ball_y"] - 40, round(16 * avg))


class TestMirrorWallReflections(unittest.TestCase):
    """Test 8: Exact mirror reflections at BALL_Y_MIN (0) and BALL_Y_MAX (183)
    for both 1-scanline and 2-scanline steps, plus SLOPE_FLAT stability."""

    def test_bottom_wall_mirror_reflection_step_1_and_2(self):
        # Step 2 from y=182: 182 + 2 = 184 -> reflects to 182, dy=UP
        h = DirectionalHarness()
        h.set_ball(x=80, y=182, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (182, DIR_UP))
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (180, DIR_UP))

        # Step 2 from y=183: 183 + 2 = 185 -> reflects to 181, dy=UP
        h = DirectionalHarness()
        h.set_ball(x=80, y=183, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (181, DIR_UP))

        # Step 1 from y=183: 183 + 1 = 184 -> reflects to 182, dy=UP
        h = DirectionalHarness()
        h.set_ball(x=80, y=183, dx=DIR_RIGHT, dy=DIR_DOWN, hits=0, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (182, DIR_UP))

    def test_top_wall_mirror_reflection_step_1_and_2(self):
        # Step 2 from y=1: 1 - 2 = -1 -> reflects to 1, dy=DOWN
        h = DirectionalHarness()
        h.set_ball(x=80, y=1, dx=DIR_RIGHT, dy=DIR_UP, hits=12, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (1, DIR_DOWN))
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (3, DIR_DOWN))

        # Step 2 from y=0: 0 - 2 = -2 -> reflects to 2, dy=DOWN
        h = DirectionalHarness()
        h.set_ball(x=80, y=0, dx=DIR_RIGHT, dy=DIR_UP, hits=12, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (2, DIR_DOWN))

        # Step 1 from y=0: 0 - 1 = -1 -> reflects to 1, dy=DOWN
        h = DirectionalHarness()
        h.set_ball(x=80, y=0, dx=DIR_RIGHT, dy=DIR_UP, hits=0, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual((h.state()["ball_y"], h.state()["ball_dy"]), (1, DIR_DOWN))

    def test_slope_flat_wall_bounce_no_oscillation_or_stall(self):
        for y0, dy0, exp_dy in ((BALL_Y_MIN, DIR_UP, DIR_DOWN), (BALL_Y_MAX, DIR_DOWN, DIR_UP)):
            h = DirectionalHarness()
            h.set_ball(x=60, y=y0, dx=DIR_RIGHT, dy=dy0,
                       hits=0, subx=0, slope=SLOPE_FLAT, suby=0)
            for _ in range(12):
                h.run_frame()
                s = h.state()
                self.assertTrue(BALL_Y_MIN <= s["ball_y"] <= BALL_Y_MAX)
            self.assertEqual(h.state()["ball_dy"], exp_dy)
            self.assertNotEqual(h.state()["ball_y"], y0)


class TestContactIntegrityAndFullTrajectories(unittest.TestCase):
    """Tests 10..16: Persistent/wrong-side contacts, zero missed collisions,
    rally resets, DUEL/SCORE, 1P/2P full trajectories, timing & PositionBall."""

    def test_persistent_and_wrong_side_contacts_do_not_retrigger_trajectory(self):
        sl_steep = C["SLOPE_STEEP"]
        h = DirectionalHarness()
        h.set_paddles(p0_y=80, p1_y=80)
        # Valid hit on P1 extreme top zone (u=2) -> UP + STEEP, hits=1
        h.set_ball(x=80, y=80, dx=DIR_RIGHT, dy=DIR_DOWN, hits=0, slope=SLOPE_FLAT)
        h.set_collisions(ball_p1=True)
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_LEFT)
        self.assertEqual(h.state()["ball_dy"], DIR_UP)
        self.assertEqual(h.state()["ball_slope"], sl_steep)
        self.assertEqual(h.state()["ball_hits"], 1)

        # Persistent contacts over bottom/center of P1 while moving LEFT must NOT change slope/dy/hits
        for by in (88, 95, 96):
            h.set_ball(y=by)
            h.set_collisions(ball_p1=True)
            h.run_frame()
            s = h.state()
            self.assertEqual(s["ball_dx"], DIR_LEFT)
            self.assertEqual(s["ball_dy"], DIR_UP)
            self.assertEqual(s["ball_slope"], sl_steep)
            self.assertEqual(s["ball_hits"], 1)

        # Wrong-side contact on P0 while moving RIGHT must NOT change slope/dy/hits
        h.set_ball(x=80, y=95, dx=DIR_RIGHT, dy=DIR_UP, hits=4, slope=SLOPE_FLAT)
        h.set_collisions(ball_p0=True)
        h.run_frame()
        s = h.state()
        self.assertEqual(s["ball_dx"], DIR_RIGHT)
        self.assertEqual(s["ball_dy"], DIR_UP)
        self.assertEqual(s["ball_slope"], SLOPE_FLAT)
        self.assertEqual(s["ball_hits"], 4)

    def test_no_missed_paddle_collisions_across_speeds_and_zones(self):
        sl_steep = C["SLOPE_STEEP"]
        for hits in (0, 6, 12):
            for slope in (SLOPE_DIAG, SLOPE_FLAT):
                for target_u, exp_slope, exp_dy in (
                    (1, sl_steep, DIR_UP),
                    (4, SLOPE_DIAG, DIR_UP),
                    (9, SLOPE_FLAT, DIR_DOWN),
                    (14, SLOPE_DIAG, DIR_DOWN),
                    (17, sl_steep, DIR_DOWN),
                ):
                    h = DirectionalHarness(game_mode=1)  # SCORE: tunneling would score!
                    py = 80
                    h.set_paddles(p0_y=py, p1_y=py)
                    # Launch 4 px left of P1_LIT_MIN (138) on the true intercept row
                    dy_lead = 4 if slope == SLOPE_DIAG else 1
                    start_y = py + target_u - 1 - dy_lead
                    h.set_ball(x=134, y=start_y, dx=DIR_RIGHT, dy=DIR_DOWN,
                               hits=hits, subx=0, slope=slope, suby=0)
                    rebounded = False
                    for _ in range(10):
                        h.set_paddles(p0_y=py, p1_y=py)
                        cycles = h.run_frame(simulate_geometry=True)
                        self.assertEqual(cycles, FRAME_CYCLES)
                        s = h.state()
                        self.assertEqual(s["score_p0"], 0, "ball tunneled past P1!")
                        if s["ball_dx"] == DIR_LEFT:
                            rebounded = True
                            self.assertEqual(s["ball_slope"], exp_slope)
                            self.assertEqual(s["ball_dy"], exp_dy)
                            break
                    self.assertTrue(
                        rebounded,
                        f"missed P1 at hits={hits}, slope={slope}, target_u={target_u}"
                    )

    def test_rally_reset_restores_trajectory_after_goal_ko_and_init(self):
        # Goal reset in SCORE mode
        h = DirectionalHarness(game_mode=1)
        h.set_ball(x=BALL_X_MAX, y=50, dx=DIR_RIGHT, dy=DIR_UP,
                   hits=10, subx=128, slope=SLOPE_FLAT, suby=192)
        h.run_frame()
        s = h.state()
        self.assertEqual(s["score_p0"], 1)
        self.assertEqual(s["ball_slope"], SLOPE_DIAG)
        self.assertEqual(s["ball_suby"], 0)
        self.assertEqual(s["ball_dy"], DIR_DOWN)
        self.assertEqual(s["ball_hits"], 0)
        self.assertEqual(s["ball_subx"], 0)

        # KO reset in SCORE mode
        h = DirectionalHarness(game_mode=1)
        h.set_ball(x=78, y=50, dx=DIR_RIGHT, dy=DIR_UP,
                   hits=8, subx=64, slope=SLOPE_FLAT, suby=128)
        h.cpu.ram[h._ram("p1_hp")] = 1
        h.set_collisions(m0_p1=True)
        h.run_frame()  # KO sets pending_rally_reset
        h.run_frame()  # VBLANK runs ResetRally
        s = h.state()
        self.assertEqual(s["score_p0"], 1)
        self.assertEqual(s["ball_slope"], SLOPE_DIAG)
        self.assertEqual(s["ball_suby"], 0)
        self.assertEqual(s["ball_dy"], DIR_DOWN)
        self.assertEqual(s["ball_hits"], 0)

    def test_full_crossing_1p_ai_and_2p_duel_score_with_position_ball_check(self):
        rom = ROM_PATH.read_bytes()
        sym = parse_symbols()
        tbl_off = sym["fineAdjustBegin"] - 0xF000
        model = PositioningModel(rom[tbl_off:tbl_off + 15])

        for mode_1p in (False, True):
            for gm in (0, 1):
                h = DirectionalHarness(mode_1p=mode_1p, game_mode=gm)
                seen_slopes = set()
                for f in range(260):
                    s = h.state()
                    # Aim P0 to alternate top/center/bottom zones across rallies
                    offset = (2, 9, 15)[(f // 80) % 3]
                    target_p0 = max(PLAYER_Y_MIN, min(PLAYER_Y_MAX, s["ball_y"] - offset))
                    swcha = 0xFF
                    if s["p0_y"] > target_p0:
                        swcha &= ~C["JOY1_UP"]
                    elif s["p0_y"] < target_p0:
                        swcha &= ~C["JOY1_DOWN"]
                    if not mode_1p:
                        target_p1 = max(PLAYER_Y_MIN, min(PLAYER_Y_MAX, s["ball_y"] - 8))
                        if s["p1_y"] > target_p1:
                            swcha &= ~C["JOY2_UP"]
                        elif s["p1_y"] < target_p1:
                            swcha &= ~C["JOY2_DOWN"]
                    h.cpu.riot[0] = swcha & 0xFF
                    cycles = h.run_frame(simulate_geometry=True)
                    self.assertEqual(cycles, FRAME_CYCLES,
                                     f"1p={mode_1p} gm={gm} f={f}: slipped scanline")
                    ns = h.state()
                    seen_slopes.add(ns["ball_slope"])
                    self.assertTrue(BALL_X_MIN <= ns["ball_x"] <= BALL_X_MAX)
                    self.assertTrue(BALL_Y_MIN <= ns["ball_y"] <= BALL_Y_MAX)
                    self.assertEqual(model.ball_rendered(ns["ball_x"]), ns["ball_x"])
                self.assertIn(SLOPE_DIAG, seen_slopes)

    def test_arena_corner_rebound_top_and_bottom_stays_262_and_in_bounds(self):
        for py, by, dy in ((PLAYER_Y_MIN, 0, DIR_UP), (PLAYER_Y_MAX, BALL_Y_MAX, DIR_DOWN)):
            h = DirectionalHarness(game_mode=0)
            h.set_paddles(p0_y=py, p1_y=py)
            h.set_ball(x=136, y=by, dx=DIR_RIGHT, dy=dy, hits=12, slope=SLOPE_DIAG)
            for _ in range(12):
                h.set_paddles(p0_y=py, p1_y=py)
                cycles = h.run_frame(simulate_geometry=True)
                self.assertEqual(cycles, FRAME_CYCLES)
                s = h.state()
                self.assertTrue(BALL_Y_MIN <= s["ball_y"] <= BALL_Y_MAX)


if __name__ == "__main__":
    unittest.main()
