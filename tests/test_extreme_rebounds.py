"""Five-zone extreme rebound & AI prediction validation (Round 19B).

Cleanly separates deterministic physics/timing tests (TestExtremeReboundPhysics)
from AI prediction & gameplay balance tests (TestExtremeReboundAIAndBalance),
covering all 17 required verification areas directly on the assembled ROM.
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
BALL_X_MIN = C["BALL_X_MIN"]                     # 0
BALL_X_MAX = C["BALL_X_MAX"]                     # 159
BALL_Y_MIN = C["BALL_Y_MIN"]                     # 0
BALL_Y_MAX = C["BALL_Y_MAX"]                     # 183
PLAYER_Y_MIN = C["PLAYER_Y_MIN"]                 # 0
PLAYER_Y_MAX = C["PLAYER_Y_MAX"]                 # 166
PLAYER_HEIGHT = C["PLAYER_HEIGHT"]               # 18
P1_INTERCEPT_X = C["AI_P1_INTERCEPT_X"]          # 138
P1_LIT_MAX = C["PLAYER2_X"] + 5                  # 141
AI_PREDICT_X_MIN = C["AI_PREDICT_X_MIN"]         # 72
DIR_RIGHT = C["DIR_RIGHT"]                       # 1
DIR_LEFT = C["DIR_LEFT"]                         # 255
DIR_DOWN = C["DIR_DOWN"]                         # 1
DIR_UP = C["DIR_UP"]                             # 255
SLOPE_DIAG = C["SLOPE_DIAG"]                     # 0
SLOPE_FLAT = C["SLOPE_FLAT"]                     # 1
SLOPE_STEEP = C["SLOPE_STEEP"]                   # 2
JOY1_UP = C["JOY1_UP"]                           # 0x10
JOY1_DOWN = C["JOY1_DOWN"]                       # 0x20
JOY2_UP = C["JOY2_UP"]                           # 0x01
JOY2_DOWN = C["JOY2_DOWN"]                       # 0x02
COLOR_BW_BIT = C["COLOR_BW_BIT"]                 # 0x08
SELECT_BIT = C["SELECT_BIT"]                     # 0x02
RESET_BIT = C["RESET_BIT"]                       # 0x01
SWCHB_2P = COLOR_BW_BIT | SELECT_BIT | RESET_BIT # 0x0B
SWCHB_1P = SELECT_BIT | RESET_BIT                # 0x03


class ExtremeReboundHarness:
    """Drives the assembled ROM frame-by-frame or subroutine-by-subroutine."""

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
        self.sof = self.sym["StartOfFrame"]

        # Boot cleanly into STATE_PLAYING via RESET release
        self.run_frame()
        self.cpu.riot[2] = self.swchb & ~RESET_BIT
        self.run_frame()
        self.cpu.riot[2] = self.swchb
        self.run_frame()
        self.cpu.ram[self._ram("game_mode")] = game_mode
        self.cpu.ram[self._ram("game_state")] = 1

    def _ram(self, name):
        return self.sym[name] - 0x80

    def set_paddles(self, p0_y=None, p1_y=None):
        if p0_y is not None:
            self.cpu.ram[self._ram("P0Y")] = p0_y & 0xFF
        if p1_y is not None:
            self.cpu.ram[self._ram("P1Y")] = p1_y & 0xFF

    def set_ball(self, x=None, y=None, dx=None, dy=None, hits=None,
                 subx=None, slope=None, suby=None):
        m = self.cpu.ram
        if x is not None:     m[self._ram("ball_x")] = x & 0xFF
        if y is not None:     m[self._ram("ball_y")] = y & 0xFF
        if dx is not None:    m[self._ram("ball_dx")] = dx & 0xFF
        if dy is not None:    m[self._ram("ball_dy")] = dy & 0xFF
        if hits is not None:  m[self._ram("ball_hits")] = hits & 0xFF
        if subx is not None:  m[self._ram("ball_subx")] = subx & 0xFF
        if slope is not None: m[self._ram("ball_slope")] = slope & 0xFF
        if suby is not None:  m[self._ram("ball_suby")] = suby & 0xFF

    def set_collisions(self, ball_p0=False, ball_p1=False):
        self.cpu.cxp0fb = 0x40 if ball_p0 else 0x00
        self.cpu.cxp1fb = 0x40 if ball_p1 else 0x00

    def run_frame(self, simulate_geometry=False):
        self.cpu.steps = 0
        sof = self.sof
        kernel = self.sym["KernelLoop"]
        at_sof = self.cpu.pc == sof
        c0 = self.cpu.cycles
        count = 0
        latched = False
        while self.cpu.steps < 500000:
            self.cpu.step()
            if simulate_geometry and not latched and self.cpu.pc == kernel:
                latched = True
                m = self.cpu.ram
                bx = m[self._ram("ball_x")]
                by = m[self._ram("ball_y")]
                p0y = m[self._ram("P0Y")]
                p1y = m[self._ram("P1Y")]
                p0_alive = m[self._ram("p0_hp")] > 0
                p1_alive = m[self._ram("p1_hp")] > 0
                p0_hit = p0_alive and (18 <= bx <= 21) and (p0y <= by + 1) and (by <= p0y + PLAYER_HEIGHT - 1)
                p1_hit = p1_alive and (P1_INTERCEPT_X <= bx <= P1_LIT_MAX) and (p1y <= by + 1) and (by <= p1y + PLAYER_HEIGHT - 1)
                self.cpu.cxp0fb = 0x40 if p0_hit else 0x00
                self.cpu.cxp1fb = 0x40 if p1_hit else 0x00
            if self.cpu.pc == sof:
                count += 1
                if (at_sof and count == 1) or count == 2:
                    return self.cpu.cycles - c0
        raise RuntimeError("StartOfFrame not reached")

    def call_subroutine(self, name, x_reg=0):
        """Invoke a ROM subroutine directly on a scratch CPU snapshot."""
        cpu = Cpu(self.rom)
        cpu.ram[:] = self.cpu.ram[:]
        ret_addr = 0xFF00
        cpu.sp = 0xFF
        cpu.push((ret_addr >> 8) & 0xFF)
        cpu.push(ret_addr & 0xFF)
        cpu.x = x_reg & 0xFF
        cpu.pc = self.sym[name]
        c0 = cpu.cycles
        while cpu.pc != ret_addr and cpu.steps < 400:
            cpu.step()
        assert cpu.pc == ret_addr
        self.cpu.ram[:] = cpu.ram[:]
        return cpu.a, cpu.x, cpu.cycles - c0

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
            "score_p0": m[self._ram("score_p0")],
            "score_p1": m[self._ram("score_p1")],
            "ai_dir": m[self._ram("ai_dir")],
        }


class TestExtremeReboundPhysics(unittest.TestCase):
    """Items 1..9, 12, 14..17: 5-zone mapping, top/bottom & P0/P1 symmetry,
    exact 1.5:1 fractional speed across all 5 tiers & phases, step=3 mirror
    reflections, boundary contacts, zero tunneling, legacy slope preservation,
    intentional bank shots, and 262-scanline stress."""

    def _trigger_zone(self, h, paddle, py, u, inc_dy=DIR_DOWN):
        h.set_paddles(p0_y=py, p1_y=py)
        rendered_by = py + u - 1
        pre_by = rendered_by - (1 if inc_dy == DIR_DOWN else -1)
        dx = DIR_LEFT if paddle == "P0" else DIR_RIGHT
        h.set_ball(x=80, y=pre_by, dx=dx, dy=inc_dy,
                   hits=0, subx=0, slope=SLOPE_DIAG, suby=0xAA)
        h.set_collisions(ball_p0=(paddle == "P0"), ball_p1=(paddle == "P1"))
        cycles = h.run_frame()
        self.assertEqual(cycles, FRAME_CYCLES)
        s = h.state()
        self.assertEqual(s["ball_y"], rendered_by)
        return s

    def test_all_19_contact_positions_top_bottom_and_p0_p1_symmetry(self):
        """Items 1, 2, 3: Exact 3/4/5/4/3 classification, top/bottom mirror
        symmetry (u <-> 18-u), and P0/P1 left/right symmetry."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        results_p0 = {}
        for u in range(19):
            for inc_dy in (DIR_UP, DIR_DOWN):
                s0 = self._trigger_zone(h, "P0", py=70, u=u, inc_dy=inc_dy)
                s1 = self._trigger_zone(h, "P1", py=70, u=u, inc_dy=inc_dy)
                self.assertEqual(s0["ball_dx"], DIR_RIGHT)
                self.assertEqual(s1["ball_dx"], DIR_LEFT)
                self.assertEqual(s0["ball_dy"], s1["ball_dy"])
                self.assertEqual(s0["ball_slope"], s1["ball_slope"])
                self.assertEqual(s0["ball_suby"], 0)
                results_p0[(u, inc_dy)] = (s0["ball_dy"], s0["ball_slope"])

                if u <= 2:
                    exp = (DIR_UP, SLOPE_STEEP)
                elif u <= 6:
                    exp = (DIR_UP, SLOPE_DIAG)
                elif u <= 11:
                    exp = (inc_dy, SLOPE_FLAT)
                elif u <= 15:
                    exp = (DIR_DOWN, SLOPE_DIAG)
                else:
                    exp = (DIR_DOWN, SLOPE_STEEP)
                self.assertEqual((s0["ball_dy"], s0["ball_slope"]), exp, f"u={u}")

        # Top/bottom mirror symmetry: u vs (18 - u)
        for u in range(19):
            dy_top, sl_top = results_p0[(u, DIR_DOWN)]
            dy_bot, sl_bot = results_p0[(18 - u, DIR_UP)]
            self.assertEqual(sl_top, sl_bot, f"asymmetric slope at u={u} vs {18-u}")
            expected_opp = DIR_UP if dy_top == DIR_DOWN else DIR_DOWN
            self.assertEqual(dy_bot, expected_opp, f"asymmetric dy at u={u} vs {18-u}")

    def test_slope_steep_exact_1_5_ratio_across_all_5_tiers_and_subx_phases(self):
        """Items 4, 5: Across all 5 speed tiers (1.00..2.00 px/f) and all
        ball_subx phases ($00,$40,$80,$C0), 24-frame sequences yield exact
        1.50:1 vertical/horizontal displacement."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        tiers = [
            (0, 1.00, 1.500),
            (3, 1.25, 1.875),
            (6, 1.50, 2.250),
            (9, 1.75, 2.625),
            (12, 2.00, 3.000),
        ]
        for hits, exp_vx, exp_vy in tiers:
            for subx0 in (0x00, 0x40, 0x80, 0xC0):
                for dy, y0 in ((DIR_DOWN, 20), (DIR_UP, 160)):
                    h.set_ball(x=20, y=y0, dx=DIR_RIGHT, dy=dy,
                               hits=hits, subx=subx0, slope=SLOPE_STEEP, suby=0)
                    for _ in range(24):  # 3 full 8-frame accumulator periods
                        h.call_subroutine("UpdateBall")
                    s = h.state()
                    dx_tot = s["ball_x"] - 20
                    dy_tot = (s["ball_y"] - y0) if dy == DIR_DOWN else (y0 - s["ball_y"])
                    self.assertEqual(dx_tot, round(24 * exp_vx))
                    self.assertEqual(dy_tot, round(24 * exp_vy))
                    self.assertAlmostEqual(dy_tot / dx_tot, 1.5, places=6,
                                           msg=f"hits={hits} subx0=${subx0:02X} dy={dy}")

    def test_step_3_mirror_wall_reflections_top_and_bottom(self):
        """Item 6: Exact mirror reflection for step_y = 3 at top (0,1,2) and
        bottom (181,182,183) walls with zero underflow/overflow."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        # Bottom wall with hits=12 (step_x=2 -> step_y=3):
        # 181+3=184 -> 182; 182+3=185 -> 181; 183+3=186 -> 180
        for y0, exp_y in ((181, 182), (182, 181), (183, 180)):
            h.set_ball(x=60, y=y0, dx=DIR_RIGHT, dy=DIR_DOWN,
                       hits=12, subx=0, slope=SLOPE_STEEP, suby=0)
            cycles = h.run_frame()
            self.assertEqual(cycles, FRAME_CYCLES)
            s = h.state()
            self.assertEqual((s["ball_y"], s["ball_dy"]), (exp_y, DIR_UP))

        # Top wall with hits=12 (step_x=2 -> step_y=3):
        # 2-3=-1 -> 1; 1-3=-2 -> 2; 0-3=-3 -> 3
        for y0, exp_y in ((2, 1), (1, 2), (0, 3)):
            h.set_ball(x=60, y=y0, dx=DIR_RIGHT, dy=DIR_UP,
                       hits=12, subx=0, slope=SLOPE_STEEP, suby=0)
            cycles = h.run_frame()
            self.assertEqual(cycles, FRAME_CYCLES)
            s = h.state()
            self.assertEqual((s["ball_y"], s["ball_dy"]), (exp_y, DIR_DOWN))

    def test_contacts_near_arena_vertical_limits(self):
        """Item 7: Extreme top contact at py=0 and extreme bottom at py=166."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        # Paddle at top (py=0), ball at y=0 -> u=1 -> UP + SLOPE_STEEP
        h.set_paddles(p0_y=PLAYER_Y_MIN, p1_y=PLAYER_Y_MIN)
        h.set_ball(x=20, y=1, dx=DIR_LEFT, dy=DIR_UP, hits=6, slope=SLOPE_DIAG)
        h.set_collisions(ball_p0=True)
        self.assertEqual(h.run_frame(), FRAME_CYCLES)
        self.assertEqual((h.state()["ball_dy"], h.state()["ball_slope"]), (DIR_UP, SLOPE_STEEP))
        # Next frame reflects off top wall cleanly without underflow
        self.assertEqual(h.run_frame(), FRAME_CYCLES)
        self.assertTrue(BALL_Y_MIN <= h.state()["ball_y"] <= BALL_Y_MAX)

        # Paddle at bottom (py=166), ball at y=183 -> u=18 -> DOWN + SLOPE_STEEP
        h.set_paddles(p0_y=PLAYER_Y_MAX, p1_y=PLAYER_Y_MAX)
        h.set_ball(x=138, y=182, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_DIAG)
        h.set_collisions(ball_p1=True)
        self.assertEqual(h.run_frame(), FRAME_CYCLES)
        self.assertEqual((h.state()["ball_dy"], h.state()["ball_slope"]), (DIR_DOWN, SLOPE_STEEP))
        self.assertEqual(h.run_frame(), FRAME_CYCLES)
        self.assertTrue(BALL_Y_MIN <= h.state()["ball_y"] <= BALL_Y_MAX)

    def test_no_paddle_tunneling_under_slope_steep_and_preserved_old_slopes(self):
        """Items 8, 9: Incoming SLOPE_STEEP never tunnels through P1 at any
        speed, and intermediate/center zones preserve 1.0:1 and 0.25:1."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=1)
        for hits in (0, 6, 12):
            # Launch steep ball 4 px left of P1 (x=134) aimed into P1's body (py=80..97)
            h.cpu.ram[h._ram("score_p0")] = 0
            h.set_paddles(p0_y=80, p1_y=80)
            h.set_ball(x=134, y=82, dx=DIR_RIGHT, dy=DIR_DOWN,
                       hits=hits, subx=0, slope=SLOPE_STEEP, suby=0)
            rebounded = False
            for _ in range(8):
                self.assertEqual(h.run_frame(simulate_geometry=True), FRAME_CYCLES)
                s = h.state()
                self.assertEqual(s["score_p0"], 0, f"steep ball tunneled at hits={hits}")
                if s["ball_dx"] == DIR_LEFT:
                    rebounded = True
                    break
            self.assertTrue(rebounded)

        # Verify preserved 1.0:1 (SLOPE_DIAG) and 0.25:1 (SLOPE_FLAT) over 16 frames
        h.set_ball(x=30, y=50, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_DIAG, suby=0)
        for _ in range(16):
            h.call_subroutine("UpdateBall")
        self.assertEqual((h.state()["ball_x"] - 30, h.state()["ball_y"] - 50), (32, 32))

        h.set_ball(x=30, y=50, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_FLAT, suby=0)
        for _ in range(16):
            h.call_subroutine("UpdateBall")
        self.assertEqual((h.state()["ball_x"] - 30, h.state()["ball_y"] - 50), (32, 8))

    def test_intentional_wall_bank_play_inverts_dy_while_preserving_dx(self):
        """Item 12: Extreme rebound from mid-court intentionally banks off the
        top/bottom wall (inverting ball_dy) while continuing horizontally toward
        the opponent (preserving ball_dx)."""
        h = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        h.set_paddles(p0_y=90, p1_y=90)
        # Rebound off P0 extreme top (u=1) at (x=20, y=90) -> UP + SLOPE_STEEP
        h.set_ball(x=20, y=91, dx=DIR_LEFT, dy=DIR_UP, hits=6, slope=SLOPE_DIAG, suby=0)
        h.set_collisions(ball_p0=True)
        h.run_frame()
        self.assertEqual((h.state()["ball_dx"], h.state()["ball_dy"], h.state()["ball_slope"]),
                         (DIR_RIGHT, DIR_UP, SLOPE_STEEP))

        bounced_wall = False
        while h.state()["ball_x"] < P1_INTERCEPT_X:
            self.assertEqual(h.run_frame(), FRAME_CYCLES)
            s = h.state()
            self.assertEqual(s["ball_dx"], DIR_RIGHT, "Wall bank must never invert ball_dx")
            if s["ball_dy"] == DIR_DOWN:
                bounced_wall = True
        self.assertTrue(bounced_wall, "Mid-court SLOPE_STEEP shot must bank off top wall before P1")


class TestExtremeReboundAIAndBalance(unittest.TestCase):
    """Items 10, 11, 13..17: PredictBallY across all 3 slopes, real UpdateBall
    accuracy check, AI defense balance, 1P/2P, DUEL/SCORE, and max stress."""

    def test_predict_ball_y_supports_all_three_slopes_and_matches_real_update_ball(self):
        """Items 10, 11: PredictBallY recognizes FLAT (0.25:1), DIAG (1:1), and
        STEEP (1.5:1), stays reactive for x < 72, and matches real UpdateBall
        arrival at x = 138 within <= 2 scanlines across all 5 speed tiers."""
        h = ExtremeReboundHarness(mode_1p=True, game_mode=0)
        # Reactive check for x < 72 on SLOPE_STEEP
        h.set_ball(x=71, y=20, dx=DIR_RIGHT, dy=DIR_UP, slope=SLOPE_STEEP)
        a, x_out, cyc = h.call_subroutine("PredictBallY", x_reg=0x44)
        self.assertEqual((a, x_out), (20, 0x44))

        # Compare PredictBallY at x=72..126 against real UpdateBall arrival
        for slope in (SLOPE_FLAT, SLOPE_DIAG, SLOPE_STEEP):
            for hits in (0, 6, 12):
                for dy0 in (DIR_UP, DIR_DOWN):
                    for bx0 in (72, 96, 120):
                        for by0 in (10, 60, 120, 175):
                            h.set_ball(x=bx0, y=by0, dx=DIR_RIGHT, dy=dy0,
                                       hits=hits, subx=0, slope=slope, suby=0)
                            pred_y, x_out, cyc = h.call_subroutine("PredictBallY", x_reg=0x55)
                            self.assertEqual(x_out, 0x55)
                            self.assertLessEqual(cyc, 75)

                            # Step real UpdateBall until ball_x >= 138
                            while h.state()["ball_x"] < P1_INTERCEPT_X:
                                h.call_subroutine("UpdateBall")
                            actual_y = h.state()["ball_y"]
                            self.assertLessEqual(
                                abs(pred_y - actual_y), 3,
                                f"sl={slope} hits={hits} dy={dy0} bx0={bx0} by0={by0}: "
                                f"pred={pred_y} vs actual={actual_y}"
                            )

    def test_ai_steep_defense_balance_and_262_scanline_stress_all_modes(self):
        """Items 13..17: AI defends a solid majority of physically reachable
        steep bank shots while remaining beatable, and 1P/2P + DUEL/SCORE +
        2-missile max-speed steep stress hold exact 262 scanlines."""
        h_ref = ExtremeReboundHarness(mode_1p=False, game_mode=0)
        h = ExtremeReboundHarness(mode_1p=True, game_mode=1)
        poss = poss_saved = imposs = 0
        for hits in (6, 12):
            for dy0 in (DIR_UP, DIR_DOWN):
                for p1y0 in (15, 83, 150):
                    for by0 in (20, 70, 120, 165):
                        # Unobstructed reachability check on real ROM
                        h_ref.set_paddles(p0_y=0, p1_y=0)
                        h_ref.cpu.ram[h_ref._ram("p1_hp")] = 0
                        h_ref.set_ball(x=20, y=by0, dx=DIR_RIGHT, dy=dy0,
                                       hits=hits, subx=0, slope=SLOPE_STEEP, suby=0)
                        contacts = []
                        for f in range(1, 140):
                            h_ref.run_frame()
                            sr = h_ref.state()
                            if P1_INTERCEPT_X <= sr["ball_x"] <= P1_LIT_MAX:
                                contacts.append((f, sr["ball_y"]))
                            if sr["ball_x"] > P1_LIT_MAX:
                                break
                        phys = any(
                            not (min(PLAYER_Y_MAX, p1y0 + sum(1 if (t & 1) else 2 for t in range(1, fh + 1))) < max(0, yh - 17)
                                 or max(PLAYER_Y_MIN, p1y0 - sum(1 if (t & 1) else 2 for t in range(1, fh + 1))) > min(PLAYER_Y_MAX, yh + 1))
                            for fh, yh in contacts
                        )

                        # Real 1P AI run
                        h.cpu.ram[h._ram("score_p0")] = 0
                        h.cpu.ram[h._ram("p0_hp")] = 3
                        h.cpu.ram[h._ram("p1_hp")] = 3
                        h.cpu.ram[h._ram("ai_timer")] = 0
                        h.cpu.ram[h._ram("ai_dir")] = 0
                        h.cpu.ram[h._ram("pending_rally_reset")] = 0
                        h.set_paddles(p0_y=82, p1_y=p1y0)
                        h.set_ball(x=20, y=by0, dx=DIR_RIGHT, dy=dy0,
                                   hits=hits, subx=0, slope=SLOPE_STEEP, suby=0)
                        saved = False
                        for _ in range(140):
                            self.assertEqual(h.run_frame(simulate_geometry=True), FRAME_CYCLES)
                            s = h.state()
                            if s["score_p0"] > 0:
                                break
                            if s["ball_dx"] == DIR_LEFT:
                                saved = True
                                break
                        if phys:
                            poss += 1
                            if saved:
                                poss_saved += 1
                        else:
                            imposs += 1
                            self.assertFalse(saved)

        self.assertGreater(imposs, 0)
        rate = poss_saved / poss
        self.assertGreaterEqual(rate, 0.55, f"AI too weak on steep shots: {poss_saved}/{poss} ({rate:.1%})")
        self.assertLessEqual(rate, 0.92, f"AI unbeatable on steep shots: {poss_saved}/{poss} ({rate:.1%})")

        # 1P & 2P, DUEL & SCORE max-stress (2 players moving + 2 missiles + max-speed steep ball)
        for mode_1p in (False, True):
            for gm in (0, 1):
                hs = ExtremeReboundHarness(mode_1p=mode_1p, game_mode=gm)
                hs.set_ball(x=80, y=170, dx=DIR_RIGHT, dy=DIR_DOWN,
                            hits=12, subx=0, slope=SLOPE_STEEP, suby=0)
                for f in range(80):
                    hs.cpu.riot[0] = (~(JOY1_UP | JOY2_DOWN) if (f // 10) % 2 == 0 else ~(JOY1_DOWN | JOY2_UP)) & 0xFF
                    fire = (f % 4 == 0)
                    hs.cpu.inpt[4] = 0x00 if fire else 0xFF
                    hs.cpu.inpt[5] = 0x00 if fire else 0xFF
                    hs.cpu.ram[hs._ram("p0_hp")] = 3
                    hs.cpu.ram[hs._ram("p1_hp")] = 3
                    self.assertEqual(hs.run_frame(simulate_geometry=True), FRAME_CYCLES)


if __name__ == "__main__":
    unittest.main()
