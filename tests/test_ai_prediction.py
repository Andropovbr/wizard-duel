"""AI geometric interception prediction validation (Round 18B).

Exercises the assembled ROM on tools/emu6502.py to verify:
  1. Direct PredictBallY accuracy for diagonal UP/DOWN and quasi-horizontal
     (SLOPE_FLAT) trajectories across ball_x = 72..138.
  2. Top and bottom wall mirror reflections (including 8-bit sum wraparound).
  3. Overflow/underflow safety (ball_x > 138, ball_y = 0/183) and register/
     scratch preservation (X = P1_CENTER, evRow = paddle step).
  4. Reactive -> predictive transition exactly at AI_PREDICT_X_MIN (72).
  5. Return to center when ball recedes (DIR_LEFT).
  6. Preserved 4-frame reaction interval, 1.5 scanlines/frame paddle speed,
     AI_DEADZONE, zero AI firing, and DUEL/SCORE compatibility.
  7. Round 18A scenario comparison directly on the real ROM, separating
     physically reachable vs physically impossible interceptions.
  8. Exact 262-scanline (19912-cycle) stability across 1P predictive AI + M0
     and 2P stress scenarios.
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
BALL_Y_MIN = C["BALL_Y_MIN"]                     # 0
BALL_Y_MAX = C["BALL_Y_MAX"]                     # 183
PLAYER_Y_MIN = C["PLAYER_Y_MIN"]                 # 0
PLAYER_Y_MAX = C["PLAYER_Y_MAX"]                 # 166
PLAYER_HEIGHT = C["PLAYER_HEIGHT"]               # 18
P1_Y_INIT = C["P1_Y_INIT"]                       # 83
P1_INTERCEPT_X = C["AI_P1_INTERCEPT_X"]          # 138
P1_LIT_MAX = C["PLAYER2_X"] + 5                  # 141
AI_PREDICT_X_MIN = C["AI_PREDICT_X_MIN"]         # 72
AI_CENTER_OFF = C["AI_PADDLE_CENTER_OFFSET"]     # 8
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


def _ref_predict(bx, by, dy, slope):
    """Reference closed-form formula (extended to 3 slopes in Round 19B)."""
    if bx < AI_PREDICT_X_MIN:
        return by
    dx = max(0, P1_INTERCEPT_X - bx)
    if slope == SLOPE_DIAG:
        dy_tot = dx
    elif slope == SLOPE_FLAT:
        dy_tot = dx >> 2
    else:
        dy_tot = dx + (dx >> 1)
    if dy == DIR_DOWN:
        s = by + dy_tot
        if s > BALL_Y_MAX:
            return 2 * BALL_Y_MAX - s
        return s
    else:
        if by >= dy_tot:
            return by - dy_tot
        return dy_tot - by


class PredictDirectRunner:
    """Invokes the assembled PredictBallY subroutine directly on emu6502."""

    def __init__(self):
        require_build()
        self.rom = load_rom(ROM_PATH)
        self.sym = parse_symbols()

    def _ram(self, name):
        return self.sym[name] - 0x80

    def call(self, bx, by, dy, slope, x_sentinel=0x5A, evrow_sentinel=0x02):
        cpu = Cpu(self.rom)
        cpu.reset()
        # Push sentinel return address $FF00 (emu6502 RTS pops directly to pc)
        ret_addr = 0xFF00
        cpu.sp = 0xFF
        cpu.push((ret_addr >> 8) & 0xFF)
        cpu.push(ret_addr & 0xFF)

        cpu.ram[self._ram("ball_x")] = bx & 0xFF
        cpu.ram[self._ram("ball_y")] = by & 0xFF
        cpu.ram[self._ram("ball_dy")] = dy & 0xFF
        cpu.ram[self._ram("ball_slope")] = slope & 0xFF
        cpu.ram[self._ram("evRow")] = evrow_sentinel & 0xFF
        cpu.x = x_sentinel & 0xFF
        cpu.pc = self.sym["PredictBallY"]

        steps = 0
        c0 = cpu.cycles
        while cpu.pc != ret_addr and steps < 200:
            cpu.step()
            steps += 1
        assert cpu.pc == ret_addr, f"PredictBallY did not RTS (pc=${cpu.pc:04X})"
        return {
            "a": cpu.a,
            "x": cpu.x,
            "evRow": cpu.ram[self._ram("evRow")],
            "cycles": cpu.cycles - c0,
        }


class AIPredictionHarness:
    """Drives the full assembled ROM frame-by-frame with geometry-based TIA latches."""

    def __init__(self, mode_1p=True, game_mode=1):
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

        # Boot into STATE_PLAYING via RESET release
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

    def set_ball(self, x=80, y=90, dx=DIR_RIGHT, dy=DIR_DOWN, hits=0,
                 subx=0, slope=SLOPE_DIAG, suby=0):
        m = self.cpu.ram
        m[self._ram("ball_x")] = x & 0xFF
        m[self._ram("ball_y")] = y & 0xFF
        m[self._ram("ball_dx")] = dx & 0xFF
        m[self._ram("ball_dy")] = dy & 0xFF
        m[self._ram("ball_hits")] = hits & 0xFF
        m[self._ram("ball_subx")] = subx & 0xFF
        m[self._ram("ball_slope")] = slope & 0xFF
        m[self._ram("ball_suby")] = suby & 0xFF

    def set_ai(self, timer=0, ai_dir=0):
        self.cpu.ram[self._ram("ai_timer")] = timer & 0xFF
        self.cpu.ram[self._ram("ai_dir")] = ai_dir & 0xFF

    def set_swcha(self, val):
        self.cpu.riot[0] = val & 0xFF

    def set_buttons(self, p0=False, p1=False):
        self.cpu.inpt[4] = 0x00 if p0 else 0xFF
        self.cpu.inpt[5] = 0x00 if p1 else 0xFF

    def run_frame(self, simulate_geometry=False):
        sof = self.sof
        kernel = self.sym["KernelLoop"]
        at_sof = self.cpu.pc == sof
        start_c = self.cpu.cycles
        count = 0
        latched = False
        steps = 0
        while steps < 500000:
            self.cpu.step()
            steps += 1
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
                    return self.cpu.cycles - start_c
        raise RuntimeError("StartOfFrame not reached")

    def state(self):
        m = self.cpu.ram
        return {
            "p0_y": m[self._ram("P0Y")],
            "p1_y": m[self._ram("P1Y")],
            "ball_x": m[self._ram("ball_x")],
            "ball_y": m[self._ram("ball_y")],
            "ball_dx": m[self._ram("ball_dx")],
            "ball_dy": m[self._ram("ball_dy")],
            "ball_hits": m[self._ram("ball_hits")],
            "ball_slope": m[self._ram("ball_slope")],
            "ai_timer": m[self._ram("ai_timer")],
            "ai_dir": m[self._ram("ai_dir")],
            "m_active": m[self._ram("m_active")],
            "score_p0": m[self._ram("score_p0")],
            "score_p1": m[self._ram("score_p1")],
        }


class TestPredictBallYDirect(unittest.TestCase):
    """Tests 1..5: Direct verification of PredictBallY 6502 math, reflections,
    clamping, overflow/underflow, threshold at X=72, and register preservation."""

    @classmethod
    def setUpClass(cls):
        cls.runner = PredictDirectRunner()

    def test_constants_match_round_18a_recommendation(self):
        self.assertEqual(P1_INTERCEPT_X, 138)
        self.assertEqual(AI_PREDICT_X_MIN, 72)

    def test_diagonal_up_and_down_without_bounce(self):
        # x=72 -> dx=66; DIAG down from y=50 -> 116; DIAG up from y=130 -> 64
        r_down = self.runner.call(bx=72, by=50, dy=DIR_DOWN, slope=SLOPE_DIAG)
        self.assertEqual(r_down["a"], 116)
        self.assertEqual(r_down["x"], 0x5A)
        self.assertEqual(r_down["evRow"], 0x02)

        r_up = self.runner.call(bx=72, by=130, dy=DIR_UP, slope=SLOPE_DIAG)
        self.assertEqual(r_up["a"], 64)
        self.assertEqual(r_up["x"], 0x5A)
        self.assertEqual(r_up["evRow"], 0x02)

    def test_quasi_horizontal_slope_flat_prediction(self):
        # x=72 -> dx=66 -> dy = 66 >> 2 = 16
        r_down = self.runner.call(bx=72, by=90, dy=DIR_DOWN, slope=SLOPE_FLAT)
        self.assertEqual(r_down["a"], 106)
        r_up = self.runner.call(bx=72, by=90, dy=DIR_UP, slope=SLOPE_FLAT)
        self.assertEqual(r_up["a"], 74)
        # Near bottom wall with SLOPE_FLAT bounce: 180 + 16 = 196 -> 366 - 196 = 170
        r_fb = self.runner.call(bx=72, by=180, dy=DIR_DOWN, slope=SLOPE_FLAT)
        self.assertEqual(r_fb["a"], 170)
        # Near top wall with SLOPE_FLAT bounce: 5 - 16 = -11 -> 11
        r_ft = self.runner.call(bx=72, by=5, dy=DIR_UP, slope=SLOPE_FLAT)
        self.assertEqual(r_ft["a"], 11)

    def test_top_and_bottom_wall_mirror_reflections(self):
        # Top bounce: x=72 (dx=66), y=10, UP -> 66 - 10 = 56
        self.assertEqual(self.runner.call(72, 10, DIR_UP, SLOPE_DIAG)["a"], 56)
        # Top boundary exact: y=0, dx=66, UP -> 66
        self.assertEqual(self.runner.call(72, 0, DIR_UP, SLOPE_DIAG)["a"], 66)
        # Exact touch y=66, dx=66, UP -> 0 (no bounce)
        self.assertEqual(self.runner.call(72, 66, DIR_UP, SLOPE_DIAG)["a"], 0)

        # Bottom bounce: x=72 (dx=66), y=170, DOWN -> S=236 -> 366-236=130
        self.assertEqual(self.runner.call(72, 170, DIR_DOWN, SLOPE_DIAG)["a"], 130)
        # Bottom boundary exact: y=183, dx=66, DOWN -> S=249 -> 366-249=117
        self.assertEqual(self.runner.call(72, 183, DIR_DOWN, SLOPE_DIAG)["a"], 117)
        # Bottom 1-line overshoot: x=137 (dx=1), y=183, DOWN -> S=184 -> 182
        self.assertEqual(self.runner.call(137, 183, DIR_DOWN, SLOPE_DIAG)["a"], 182)

    def test_overflow_underflow_and_past_intercept_plane_safety(self):
        # ball_x >= 138 (at or past P1): dx must clamp to 0 -> return ball_y
        for bx in (138, 139, 145, 159):
            for by in (0, 90, 183):
                for dy in (DIR_UP, DIR_DOWN):
                    for slope in (SLOPE_DIAG, SLOPE_FLAT):
                        res = self.runner.call(bx, by, dy, slope)
                        self.assertEqual(res["a"], by,
                                         f"past-P1 mismatch bx={bx} by={by} dy={dy} sl={slope}")
                        self.assertEqual(res["x"], 0x5A)
                        self.assertEqual(res["evRow"], 0x02)

    def test_reactive_to_predictive_transition_at_x72(self):
        # For ball_x < 72, always returns current ball_y (reactive)
        for bx in (0, 20, 50, 71):
            for by in (10, 90, 170):
                res = self.runner.call(bx, by, DIR_UP, SLOPE_DIAG)
                self.assertEqual(res["a"], by, f"bx={bx} (<72) must stay reactive")
        # At ball_x == 72, switches immediately to geometric intercept
        res = self.runner.call(72, 10, DIR_UP, SLOPE_DIAG)
        self.assertEqual(res["a"], 56)

    def test_exhaustive_grid_matches_reference_formula_and_bounded_cycles(self):
        for bx in (0, 40, 71, 72, 85, 105, 125, 137, 138, 150):
            for by in range(0, BALL_Y_MAX + 1, 13):
                for dy in (DIR_UP, DIR_DOWN):
                    for slope in (SLOPE_DIAG, SLOPE_FLAT, SLOPE_STEEP):
                        res = self.runner.call(bx, by, dy, slope)
                        exp = _ref_predict(bx, by, dy, slope)
                        self.assertEqual(res["a"], exp,
                                         f"bx={bx} by={by} dy={dy} sl={slope}")
                        self.assertTrue(BALL_Y_MIN <= res["a"] <= BALL_Y_MAX)
                        # Round 19B 3-slope PredictBallY budget is 17..71 cycles
                        self.assertLessEqual(res["cycles"], 71)


class TestAIBehaviorAndConstraints(unittest.TestCase):
    """Tests 5..10: Reactive/predictive switch in live frames, return to center,
    4-frame cadence, 1.5 paddle speed, no AI fire, DUEL & SCORE compatibility."""

    def test_live_frame_reactive_below_72_vs_predictive_at_72(self):
        # Setup: P1Y=30 (center=38), ball at y=10 moving UP (DIAG).
        # At x=60 (<72): reactive target=10 < 38 -> AI decides UP (ai_dir=1).
        h1 = AIPredictionHarness(mode_1p=True, game_mode=1)
        h1.set_paddles(p0_y=82, p1_y=30)
        h1.set_ball(x=60, y=10, dx=DIR_RIGHT, dy=DIR_UP, hits=6, slope=SLOPE_DIAG)
        h1.set_ai(timer=3, ai_dir=0)  # next frame ai_timer=4 -> decision frame
        h1.run_frame()
        self.assertEqual(h1.state()["ai_dir"], 1,
                         "ball_x=60 (<72) must chase ball_y=10 (UP)")

        # At x=72 (>=72): predicted post-bounce target = 66-10 = 56 > 38 -> AI decides DOWN (ai_dir=2)!
        h2 = AIPredictionHarness(mode_1p=True, game_mode=1)
        h2.set_paddles(p0_y=82, p1_y=30)
        h2.set_ball(x=72, y=10, dx=DIR_RIGHT, dy=DIR_UP, hits=6, slope=SLOPE_DIAG)
        h2.set_ai(timer=3, ai_dir=0)
        h2.run_frame()
        self.assertEqual(h2.state()["ai_dir"], 2,
                         "ball_x=72 (>=72) must anticipate post-bounce y=56 (DOWN)")

    def test_return_to_center_when_ball_recedes(self):
        h = AIPredictionHarness(mode_1p=True, game_mode=1)
        h.set_paddles(p0_y=82, p1_y=20)
        for _ in range(32):
            # Even with ball_x >= 72, DIR_LEFT must ignore prediction and return to center (83)
            h.set_ball(x=100, y=10, dx=DIR_LEFT, dy=DIR_UP, hits=6, slope=SLOPE_DIAG)
            h.run_frame()
        self.assertGreater(h.state()["p1_y"], 50, "AI must return toward center when ball moves left")

    def test_four_frame_reaction_delay_and_1_5_speed_preserved(self):
        h = AIPredictionHarness(mode_1p=True, game_mode=1)
        h.set_paddles(p0_y=82, p1_y=80)
        h.set_ai(timer=3, ai_dir=0)
        # Frame 1 (ai_timer=4, decision): ball at x=72, y=120, DOWN -> pred=180 -> DOWN (2)
        h.set_ball(x=72, y=120, dx=DIR_RIGHT, dy=DIR_DOWN, hits=0, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual(h.state()["ai_dir"], 2)
        y_f1 = h.state()["p1_y"]
        self.assertEqual(y_f1, 82)  # even frame -> +2

        # Frames 2..4 (non-decision): flip ball high up; AI must NOT change ai_dir yet
        steps = [y_f1 - 80]
        prev = y_f1
        for _ in range(3):
            h.set_ball(x=72, y=80, dx=DIR_RIGHT, dy=DIR_UP, hits=0, slope=SLOPE_DIAG)
            h.run_frame()
            self.assertEqual(h.state()["ai_dir"], 2,
                             "AI must hold direction across 4-frame reaction window")
            cur = h.state()["p1_y"]
            steps.append(cur - prev)
            prev = cur
        self.assertEqual(steps, [2, 1, 2, 1])  # exact 6 scanlines / 4 frames = 1.5 avg

        # Frame 5 (ai_timer=8, decision): now updates to UP (pred = 80-66 = 14 < center)
        h.set_ball(x=72, y=80, dx=DIR_RIGHT, dy=DIR_UP, hits=0, slope=SLOPE_DIAG)
        h.run_frame()
        self.assertEqual(h.state()["ai_dir"], 1)

    def test_no_ai_firing_and_duel_score_compatibility(self):
        for gm in (0, 1):
            h = AIPredictionHarness(mode_1p=True, game_mode=gm)
            h.set_buttons(p0=False, p1=True)  # P1 button held must stay ignored in 1P
            h.set_ball(x=75, y=15, dx=DIR_RIGHT, dy=DIR_UP, hits=9, slope=SLOPE_DIAG)
            for _ in range(25):
                cycles = h.run_frame(simulate_geometry=True)
                self.assertEqual(cycles, FRAME_CYCLES)
                self.assertEqual(h.state()["m_active"] & 0x02, 0)
            # P0 can still fire normally in 1P
            h.set_buttons(p0=True, p1=False)
            cycles = h.run_frame()
            self.assertEqual(cycles, FRAME_CYCLES)
            self.assertEqual(h.state()["m_active"] & 0x01, 1)


class TestRound18AComparisonAndStability(unittest.TestCase):
    """Tests 11..12 + Round 18A real-ROM fast-diagonal & wall-bounce verification,
    separating physically reachable from physically impossible shots."""

    def _run_rom_shot(self, h_ref, h, by0, dy0, hits, slope, p1y0):
        """Run a single ball crossing from x=20 on the real assembled ROM."""
        # First compute physical reachability from pure ball trajectory on ROM
        # (MODE_DUEL with dead P1 so ball crosses unobstructed without KO reset)
        h_ref.cpu.steps = 0
        h_ref.set_paddles(p0_y=0, p1_y=0)
        h_ref.cpu.ram[h_ref._ram("p1_hp")] = 0
        h_ref.cpu.ram[h_ref._ram("m_active")] = 0
        h_ref.set_ball(x=20, y=by0, dx=DIR_RIGHT, dy=dy0, hits=hits, slope=slope)
        h_ref.set_ai(timer=0, ai_dir=0)
        contacts = []
        bounced = False
        prev_dy = dy0
        for f in range(1, 160):
            h_ref.run_frame(simulate_geometry=False)
            s = h_ref.state()
            if s["ball_dy"] != prev_dy:
                bounced = True
                prev_dy = s["ball_dy"]
            if P1_INTERCEPT_X <= s["ball_x"] <= P1_LIT_MAX:
                contacts.append((f, s["ball_y"]))
            if s["ball_x"] > P1_LIT_MAX:
                break

        phys_possible = False
        for f_hit, y_hit in contacts:
            reach = sum(1 if (t & 1) else 2 for t in range(1, f_hit + 1))
            lo = max(PLAYER_Y_MIN, p1y0 - reach)
            hi = min(PLAYER_Y_MAX, p1y0 + reach)
            if not (hi < max(0, y_hit - (PLAYER_HEIGHT - 1)) or lo > min(PLAYER_Y_MAX, y_hit + 1)):
                phys_possible = True
                break

        # Now run with real 1P AI on assembled ROM
        h.cpu.steps = 0
        h.cpu.ram[h._ram("score_p0")] = 0
        h.cpu.ram[h._ram("score_p1")] = 0
        h.cpu.ram[h._ram("p0_hp")] = 3
        h.cpu.ram[h._ram("p1_hp")] = 3
        h.cpu.ram[h._ram("m_active")] = 0
        h.cpu.ram[h._ram("pending_rally_reset")] = 0
        h.set_paddles(p0_y=82, p1_y=p1y0)
        h.set_ball(x=20, y=by0, dx=DIR_RIGHT, dy=dy0, hits=hits, slope=slope)
        h.set_ai(timer=0, ai_dir=0)
        saved = False
        for _ in range(160):
            cycles = h.run_frame(simulate_geometry=True)
            self.assertEqual(cycles, FRAME_CYCLES)
            s = h.state()
            if s["score_p0"] > 0:
                break
            if s["ball_dx"] == DIR_LEFT:
                saved = True
                break
        return saved, phys_possible, bounced

    def test_real_rom_fast_diagonal_improvement_and_beatability(self):
        """On real assembled ROM, fast diagonals (hits=9,12) improve strongly over
        Round 17's ~27% baseline while remaining beatable (<95% saved)."""
        h_ref = AIPredictionHarness(mode_1p=False, game_mode=0)
        h = AIPredictionHarness(mode_1p=True, game_mode=1)
        poss = poss_saved = imposs = b_poss = b_saved = 0
        for hits in (9, 12):
            for dy in (DIR_UP, DIR_DOWN):
                for p1y0 in (10, 83, 156):
                    for by0 in (18, 58, 98, 138, 166):
                        saved, phys, bounced = self._run_rom_shot(h_ref, h, by0, dy, hits, SLOPE_DIAG, p1y0)
                        if phys:
                            poss += 1
                            if saved:
                                poss_saved += 1
                            if bounced:
                                b_poss += 1
                                if saved:
                                    b_saved += 1
                        else:
                            imposs += 1
                            self.assertFalse(saved, "Physically impossible shot cannot be saved")

        self.assertGreater(imposs, 0, "Scenario suite must include physically impossible shots")
        save_rate = poss_saved / poss
        bounce_rate = b_saved / b_poss
        # Round 17 reactive baseline was ~27% on fast diagonals; Round 18A predicted ~73%
        self.assertGreaterEqual(save_rate, 0.60,
                                f"Fast diagonal defense too weak: {poss_saved}/{poss} ({save_rate:.1%})")
        self.assertLessEqual(save_rate, 0.92,
                             f"AI became nearly unbeatable on fast diagonals: {poss_saved}/{poss} ({save_rate:.1%})")
        self.assertGreaterEqual(bounce_rate, 0.70,
                                f"Wall-bounce defense too weak: {b_saved}/{b_poss} ({bounce_rate:.1%})")

    def test_262_scanline_stress_1p_predictive_ai_and_2p_unchanged(self):
        """1P predictive AI + P0 moving + M0 firing + fast bouncing ball, and 2P
        simultaneous movement + 2 missiles stay at exact 262 scanlines."""
        for mode_1p in (True, False):
            for gm in (0, 1):
                h = AIPredictionHarness(mode_1p=mode_1p, game_mode=gm)
                h.set_ball(x=72, y=170, dx=DIR_RIGHT, dy=DIR_DOWN, hits=12, slope=SLOPE_DIAG)
                for f in range(90):
                    if (f // 12) % 2 == 0:
                        h.set_swcha(~(JOY1_DOWN | JOY2_UP) & 0xFF)
                    else:
                        h.set_swcha(~(JOY1_UP | JOY2_DOWN) & 0xFF)
                    fire = (f % 4 == 0)
                    h.set_buttons(p0=fire, p1=fire)
                    h.cpu.ram[h._ram("p0_hp")] = 3
                    h.cpu.ram[h._ram("p1_hp")] = 3
                    cycles = h.run_frame(simulate_geometry=True)
                    self.assertEqual(cycles, FRAME_CYCLES,
                                     f"Scanline slip 1p={mode_1p} gm={gm} f={f}: {cycles}")


if __name__ == "__main__":
    unittest.main()
