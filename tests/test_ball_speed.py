"""Progressive ball speed validation (Round 15).

Exercises the assembled ROM on the deterministic 6502 emulator (tools/emu6502.py)
and verifies:
  * initial horizontal speed = 1.00 px/frame;
  * deterministic speed progression across valid paddle rebounds:
      0..2 -> 1.00, 3..5 -> 1.25, 6..8 -> 1.50, 9..11 -> 1.75, 12+ -> 2.00 px/frame;
  * max speed cap at 12 rebounds / 2.00 px/frame;
  * no acceleration from wall bounces, DUEL edge bounces, persistent multi-frame
    contacts, wrong-side paddle contacts, or goals/KOs;
  * clamping at [BALL_X_MIN, BALL_X_MAX] (no coordinate overflow/underflow at 2 px/frame);
  * full-trajectory paddle collision simulation (with kernel event-table + TIA
    geometry latch injection) at all speeds, including near top/bottom edges;
  * SCORE goal detection and speed reset on goal, KO, and InitGame;
  * compatibility with 1P AI and 2P controls, plus 262-scanline frame stability.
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
PLAYER_Y_MAX = C["PLAYER_Y_MAX"]     # 166
PLAYER1_X = C["PLAYER1_X"]           # 16 (lit pixels 18..21 from PADDLE_BITS %00111100)
PLAYER2_X = C["PLAYER2_X"]           # 136 (lit pixels 138..141 from PADDLE_BITS %00111100)
DIR_RIGHT = C["DIR_RIGHT"]           # 1
DIR_LEFT = C["DIR_LEFT"]             # $FF
DIR_DOWN = C["DIR_DOWN"]             # 1
DIR_UP = C["DIR_UP"]                 # $FF
JOY2_UP = C["JOY2_UP"]
JOY2_DOWN = C["JOY2_DOWN"]
SWCHB_2P = C["COLOR_BW_BIT"] | C["SELECT_BIT"] | C["RESET_BIT"]  # 0x0B (COLOR = 2P)
SWCHB_1P = C["SELECT_BIT"] | C["RESET_BIT"]  # 0x03 (B/W = 1P)
FRAME_CYCLES = 262 * 76              # 19912

P0_LIT_MIN = PLAYER1_X + 2           # 18
P0_LIT_MAX = PLAYER1_X + 5           # 21
P1_LIT_MIN = PLAYER2_X + 2           # 138
P1_LIT_MAX = PLAYER2_X + 5           # 141


class BallSpeedHarness:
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

    def set_ball(self, x=None, y=None, dx=None, dy=None, hits=None, subx=None):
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
        """Assert CXP0FB/CXP1FB latches iff rendered Ball overlaps alive P0/P1."""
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
            "p0_y": m[self._ram("P0Y")],
            "p1_y": m[self._ram("P1Y")],
            "p0_hp": m[self._ram("p0_hp")],
            "p1_hp": m[self._ram("p1_hp")],
            "score_p0": m[self._ram("score_p0")],
            "score_p1": m[self._ram("score_p1")],
            "game_state": m[self._ram("game_state")],
            "game_mode": m[self._ram("game_mode")],
        }


class TestSpeedProgression(unittest.TestCase):
    """Initial speed, per-tier averages, max cap, and determinism."""

    def test_initial_speed_is_one_pixel_per_frame(self):
        h = BallSpeedHarness()
        h.set_ball(x=50, y=90, dx=DIR_RIGHT, dy=DIR_DOWN)
        xs = [h.state()["ball_x"]]
        for _ in range(10):
            h.run_frame()
            xs.append(h.state()["ball_x"])
        self.assertEqual(xs, list(range(50, 61)))

    def test_average_horizontal_speeds_match_tiers(self):
        expected = [
            (0, 1.00),
            (2, 1.00),
            (3, 1.25),
            (5, 1.25),
            (6, 1.50),
            (8, 1.50),
            (9, 1.75),
            (11, 1.75),
            (12, 2.00),
            (20, 2.00),  # defensive cap even if ball_hits > 12
        ]
        for hits, avg in expected:
            for direction in (DIR_RIGHT, DIR_LEFT):
                h = BallSpeedHarness()
                start_x = 40 if direction == DIR_RIGHT else 120
                h.set_ball(x=start_x, y=90, dx=direction, dy=DIR_DOWN, hits=hits, subx=0)
                steps = []
                prev_x = start_x
                for _ in range(16):
                    h.run_frame()
                    cur_x = h.state()["ball_x"]
                    delta = (cur_x - prev_x) if direction == DIR_RIGHT else (prev_x - cur_x)
                    self.assertIn(delta, (1, 2), f"step {delta} out of [1,2] at hits={hits}")
                    steps.append(delta)
                    prev_x = cur_x
                measured_avg = sum(steps) / len(steps)
                self.assertAlmostEqual(
                    measured_avg, avg, places=5,
                    msg=f"hits={hits}, dir={direction}: expected {avg}, got {measured_avg} ({steps})")

    def test_progression_through_valid_rebounds_and_cap(self):
        h = BallSpeedHarness()
        h.set_ball(x=78, y=90, dx=DIR_RIGHT, dy=DIR_DOWN)
        self.assertEqual(h.state()["ball_hits"], 0)
        for i in range(1, 16):
            # Alternate hitting P1 (when moving right) and P0 (when moving left)
            if h.state()["ball_dx"] == DIR_RIGHT:
                h.set_collisions(ball_p1=True)
            else:
                h.set_collisions(ball_p0=True)
            h.run_frame()
            expected_hits = min(i, BALL_HITS_MAX)
            self.assertEqual(h.state()["ball_hits"], expected_hits,
                             f"rebound {i}: expected hits={expected_hits}")

    def test_movement_is_deterministic_across_runs(self):
        traces = []
        for _ in range(2):
            h = BallSpeedHarness()
            h.set_ball(x=50, y=80, dx=DIR_RIGHT, dy=DIR_DOWN, hits=7, subx=0)
            trace = []
            for _ in range(24):
                h.run_frame()
                s = h.state()
                trace.append((s["ball_x"], s["ball_y"], s["ball_dx"], s["ball_dy"], s["ball_subx"]))
            traces.append(trace)
        self.assertEqual(traces[0], traces[1])


class TestReboundCountingRules(unittest.TestCase):
    """Only valid horizontal-reversing paddle contacts increment ball_hits."""

    def test_no_acceleration_on_wall_bounces(self):
        h = BallSpeedHarness()
        # Bounce repeatedly off top and bottom walls in mid-arena
        h.set_ball(x=78, y=BALL_Y_MIN, dx=DIR_RIGHT, dy=DIR_UP, hits=3, subx=0)
        for _ in range(4):
            h.run_frame()
        self.assertEqual(h.state()["ball_dy"], DIR_DOWN)
        self.assertEqual(h.state()["ball_hits"], 3)

        h.set_ball(x=78, y=BALL_Y_MAX, dx=DIR_LEFT, dy=DIR_DOWN, hits=3, subx=0)
        for _ in range(4):
            h.run_frame()
        self.assertEqual(h.state()["ball_dy"], DIR_UP)
        self.assertEqual(h.state()["ball_hits"], 3)

    def test_no_acceleration_on_persistent_consecutive_contact(self):
        h = BallSpeedHarness()
        h.set_ball(x=80, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=2, subx=0)
        # Frame 0: hits P1 while moving right -> valid rebound (+1 => 3)
        h.set_collisions(ball_p1=True)
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_LEFT)
        self.assertEqual(h.state()["ball_hits"], 3)
        # Frames 1..5: P1 latch stays asserted (ball still overlapping paddle)
        for _ in range(5):
            h.set_collisions(ball_p1=True)
            h.run_frame()
            self.assertEqual(h.state()["ball_hits"], 3,
                             "persistent contact must not re-increment ball_hits")

    def test_no_acceleration_on_duel_edge_bounces(self):
        h = BallSpeedHarness(game_mode=0)  # DUEL
        h.set_ball(x=BALL_X_MAX, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=4, subx=0)
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_LEFT)
        self.assertEqual(h.state()["ball_hits"], 4)

        h.set_ball(x=BALL_X_MIN, y=90, dx=DIR_LEFT, dy=DIR_DOWN, hits=4, subx=0)
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_RIGHT)
        self.assertEqual(h.state()["ball_hits"], 4)

    def test_no_acceleration_on_wrong_side_paddle_contact(self):
        h = BallSpeedHarness()
        # Ball already moving right while touching P0 (no direction change)
        h.set_ball(x=78, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=5, subx=0)
        h.set_collisions(ball_p0=True)
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_RIGHT)
        self.assertEqual(h.state()["ball_hits"], 5)


class TestBoundaryAndGeometrySafety(unittest.TestCase):
    """Clamping, no overflow/underflow, full collision sweep at all speeds."""

    def test_no_overflow_or_underflow_at_max_speed_boundaries(self):
        # Right edge clamping from x=158 moving right at 2 px/frame (DUEL)
        h = BallSpeedHarness(game_mode=0)
        h.set_ball(x=BALL_X_MAX - 1, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12)
        h.run_frame()
        self.assertEqual(h.state()["ball_x"], BALL_X_MAX, "must clamp to BALL_X_MAX")
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_LEFT)
        self.assertEqual(h.state()["ball_x"], BALL_X_MAX - 2)

        # Left edge clamping from x=1 moving left at 2 px/frame (DUEL)
        h.set_ball(x=1, y=90, dx=DIR_LEFT, dy=DIR_DOWN, hits=12)
        h.run_frame()
        self.assertEqual(h.state()["ball_x"], BALL_X_MIN, "must clamp to BALL_X_MIN")
        h.run_frame()
        self.assertEqual(h.state()["ball_dx"], DIR_RIGHT)
        self.assertEqual(h.state()["ball_x"], 2)

    def test_paddle_collisions_never_tunnel_at_any_speed(self):
        """Sweep starting X offsets and all speed tiers (0..12 hits) using real
        paddle/ball geometry and verify P0/P1 always catch the ball."""
        for hits in (0, 3, 6, 9, 12):
            for offset in (0, 1):
                # Test P1 catch (approaching right)
                h = BallSpeedHarness(game_mode=1)  # SCORE: if it tunneled, P0 would score!
                h.set_paddles(p0_y=80, p1_y=80)
                h.set_ball(x=130 + offset, y=85, dx=DIR_RIGHT, dy=0, hits=hits, subx=0)
                # Freeze vertical motion by testing pure horizontal sweep? dy=1 moves only 5 lines
                h.set_ball(x=130 + offset, y=85, dx=DIR_RIGHT, dy=DIR_DOWN, hits=hits, subx=0)
                rebounded = False
                for _ in range(15):
                    h.set_paddles(p0_y=80, p1_y=80)
                    h.run_frame(simulate_geometry=True)
                    s = h.state()
                    self.assertEqual(s["score_p0"], 0,
                                     f"ball tunneled past P1 at hits={hits}, offset={offset}!")
                    if s["ball_dx"] == DIR_LEFT:
                        rebounded = True
                        break
                self.assertTrue(rebounded, f"ball never hit P1 at hits={hits}, offset={offset}")

                # Test P0 catch (approaching left)
                h = BallSpeedHarness(game_mode=1)
                h.set_paddles(p0_y=80, p1_y=80)
                h.set_ball(x=29 - offset, y=85, dx=DIR_LEFT, dy=DIR_DOWN, hits=hits, subx=0)
                rebounded = False
                for _ in range(15):
                    h.set_paddles(p0_y=80, p1_y=80)
                    h.run_frame(simulate_geometry=True)
                    s = h.state()
                    self.assertEqual(s["score_p1"], 0,
                                     f"ball tunneled past P0 at hits={hits}, offset={offset}!")
                    if s["ball_dx"] == DIR_RIGHT:
                        rebounded = True
                        break
                self.assertTrue(rebounded, f"ball never hit P0 at hits={hits}, offset={offset}")

    def test_rebounds_near_top_and_bottom_arena_bounds(self):
        for py, by, dy in ((0, 2, DIR_UP), (PLAYER_Y_MAX, BALL_Y_MAX - 2, DIR_DOWN)):
            h = BallSpeedHarness(game_mode=1)
            h.set_paddles(p0_y=py, p1_y=py)
            h.set_ball(x=134, y=by, dx=DIR_RIGHT, dy=dy, hits=12)
            rebounded = False
            for _ in range(8):
                h.set_paddles(p0_y=py, p1_y=py)
                cycles = h.run_frame(simulate_geometry=True)
                self.assertEqual(cycles, FRAME_CYCLES)
                s = h.state()
                self.assertTrue(BALL_Y_MIN <= s["ball_y"] <= BALL_Y_MAX)
                if s["ball_dx"] == DIR_LEFT:
                    rebounded = True
                    break
            self.assertTrue(rebounded, f"failed near-edge rebound at py={py}, by={by}")

    def test_position_ball_valid_across_all_clamped_coordinates(self):
        from common import parse_listing
        rom = ROM_PATH.read_bytes()
        sym = parse_symbols()
        tbl_off = sym["fineAdjustBegin"] - 0xF000
        model = PositioningModel(rom[tbl_off:tbl_off + 15])
        h = BallSpeedHarness(game_mode=0)
        h.set_ball(x=154, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12)
        for _ in range(10):
            h.run_frame()
            bx = h.state()["ball_x"]
            self.assertTrue(BALL_X_MIN <= bx <= BALL_X_MAX)
            self.assertEqual(model.ball_rendered(bx), bx,
                             f"PositionBall mismatch at ball_x={bx}")


class TestScoreResetsAndModes(unittest.TestCase):
    """SCORE goals, resets after goal/KO/InitGame, 1P AI, 2P controls, multi-rally."""

    def test_score_goal_detected_and_speed_reset_at_max_speed(self):
        h = BallSpeedHarness(game_mode=1)  # SCORE
        # Start at x=158 moving right at 2 px/frame (clamps to 159 on frame 1, scores on frame 2)
        h.set_ball(x=BALL_X_MAX - 1, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, subx=128)
        h.run_frame()
        self.assertEqual(h.state()["score_p0"], 0)
        self.assertEqual(h.state()["ball_x"], BALL_X_MAX)
        h.run_frame()
        s = h.state()
        self.assertEqual(s["score_p0"], 1, "right goal must score at max speed")
        self.assertEqual(s["ball_hits"], 0, "ResetRally must reset ball_hits after goal")
        self.assertEqual(s["ball_subx"], 0, "ResetRally must reset ball_subx after goal")
        self.assertEqual(s["ball_x"], BALL_X_INIT)
        self.assertEqual(s["ball_dx"], DIR_LEFT)

        # Left goal from x=1 moving left at 2 px/frame
        h.set_ball(x=1, y=90, dx=DIR_LEFT, dy=DIR_DOWN, hits=12, subx=128)
        h.run_frame()
        self.assertEqual(h.state()["ball_x"], BALL_X_MIN)
        h.run_frame()
        s = h.state()
        self.assertEqual(s["score_p1"], 1, "left goal must score at max speed")
        self.assertEqual(s["ball_hits"], 0)
        self.assertEqual(s["ball_subx"], 0)

    def test_speed_reset_after_ko(self):
        h = BallSpeedHarness(game_mode=1)  # SCORE
        h.set_ball(x=78, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=10, subx=64)
        h.cpu.ram[h._ram("p1_hp")] = 1
        h.set_collisions(m0_p1=True)
        h.run_frame()  # KO triggers pending_rally_reset
        h.run_frame()  # StartOfFrame runs ResetRally
        s = h.state()
        self.assertEqual(s["score_p0"], 1)
        self.assertEqual(s["ball_hits"], 0, "KO rally reset must clear ball_hits")
        self.assertEqual(s["ball_subx"], 0, "KO rally reset must clear ball_subx")

    def test_speed_reset_on_init_game(self):
        h = BallSpeedHarness(game_mode=0)  # DUEL
        h.set_ball(hits=9, subx=192)
        h.run_frame()
        # Return to menu via RESET, then release RESET to start a new game via InitGame
        h.cpu.riot[2] = SWCHB_2P & ~C["RESET_BIT"]
        h.run_frame()
        h.cpu.riot[2] = SWCHB_2P
        h.run_frame()
        # Press & release RESET in menu -> InitGame
        h.cpu.riot[2] = SWCHB_2P & ~C["RESET_BIT"]
        h.run_frame()
        h.cpu.riot[2] = SWCHB_2P
        h.run_frame()
        s = h.state()
        self.assertEqual(s["game_state"], 1)
        self.assertEqual(s["ball_hits"], 0)
        self.assertEqual(s["ball_subx"], 0)

    def test_1p_ai_multi_rally_full_trajectory_262_scanlines(self):
        """Simulate a full 600-frame 1P SCORE match with AI controlling P1 and
        human moving P0, accumulating speed across rebounds, scoring goals, and
        holding 262 scanlines on every frame."""
        h = BallSpeedHarness(mode_1p=True, game_mode=1)
        max_hits_seen = 0
        for segment in range(2):
            if segment > 0:
                # Preserve exact CPU/RAM state into a fresh Cpu so emu6502's
                # 2M per-instance step guard does not fire after 330 frames.
                saved_ram = bytearray(h.cpu.ram)
                saved_pc = h.cpu.pc
                saved_sp = h.cpu.sp
                saved_timer = h.cpu.timer
                saved_riot = list(h.cpu.riot)
                saved_tia = list(h.cpu.tia)
                h = BallSpeedHarness(mode_1p=True, game_mode=1)
                h.cpu.ram[:] = saved_ram
                h.cpu.pc = saved_pc
                h.cpu.sp = saved_sp
                h.cpu.timer = saved_timer
                h.cpu.riot[:] = saved_riot
                h.cpu.tia[:] = saved_tia
            for frame in range(300):
                # Move P0 toward ball_y so P0 returns shots while AI controls P1
                s = h.state()
                p0_center = s["p0_y"] + 8
                if s["ball_y"] < p0_center - 2:
                    h.cpu.riot[0] = (~C["JOY1_UP"]) & 0xFF
                elif s["ball_y"] > p0_center + 2:
                    h.cpu.riot[0] = (~C["JOY1_DOWN"]) & 0xFF
                else:
                    h.cpu.riot[0] = 0xFF
                cycles = h.run_frame(simulate_geometry=True)
                self.assertEqual(cycles, FRAME_CYCLES,
                                 f"seg {segment} frame {frame} slipped scanline count")
                s = h.state()
                max_hits_seen = max(max_hits_seen, s["ball_hits"])
                self.assertTrue(BALL_X_MIN <= s["ball_x"] <= BALL_X_MAX)
                self.assertTrue(BALL_Y_MIN <= s["ball_y"] <= BALL_Y_MAX)
        self.assertGreaterEqual(max_hits_seen, 3,
                                "multi-rally 1P simulation should achieve multiple rebounds")

    def test_2p_controls_unchanged_during_accelerated_duel(self):
        h = BallSpeedHarness(mode_1p=False, game_mode=0)
        h.set_ball(hits=12)
        p1_start = h.state()["p1_y"]
        # Round 17 balanced paddle speed: 2 frames DOWN -> +3, 2 frames UP -> -3
        h.cpu.riot[0] = (~JOY2_DOWN) & 0xFF
        h.run_frame()
        self.assertGreater(h.state()["p1_y"], p1_start)
        h.run_frame()
        self.assertEqual(h.state()["p1_y"], p1_start + 3)
        h.cpu.riot[0] = (~JOY2_UP) & 0xFF
        h.run_frame()
        self.assertLess(h.state()["p1_y"], p1_start + 3)
        h.run_frame()
        self.assertEqual(h.state()["p1_y"], p1_start)


if __name__ == "__main__":
    unittest.main()
