#!/usr/bin/env python3
"""Measure Wizard Duel metrics and persist benchmark history.

Usage:
    python tools/benchmark.py             measure, update latest.md + history
    python tools/benchmark.py --history   only append to history.csv
    python tools/benchmark.py --json      print metrics as JSON (no persistence)
    python tools/benchmark.py --update-baseline
                                           refresh docs/benchmarks/baseline.json
                                           from the current metrics

Metrics measured from the build artifacts (deterministic, no display):

  * ROM used / available
  * RAM used / available
  * frame scanlines (from constants)
  * kernel worst/best-case cycles (recomputed from the listing)
  * kernel slack = kernel_budget - kernel_worst
  * VBLANK / OVERSCAN timer values

The regression comparison (tools/regression.py) uses the base branch or the
persisted baseline.json, never the most recent history row, so accumulated
regressions within a branch cannot hide behind its own latest run.
"""

import argparse
import csv
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from common import (BUILD_DIR, DOCS_DIR, ROOT, ROM_PATH, parse_listing,
                    parse_symbols, ram_usage, rom_usage)
from emu6502 import Cpu, load_rom
from test_timing import (SCANLINE_BUDGET, TestKernelCycleBudget,
                         read_constants)

BENCH_DIR = DOCS_DIR / "benchmarks"
LATEST = BENCH_DIR / "latest.md"
HISTORY = BENCH_DIR / "history.csv"
BASELINE = BENCH_DIR / "baseline.json"

# Stable ordering for metrics and CSV columns.
FIELDNAMES = [
    "rom_used", "rom_available", "ram_used", "ram_available",
    "scanlines", "gameplay_scanlines",
    "kernel_worst", "kernel_best", "kernel_budget", "kernel_slack",
    "vblank_timer", "vblank_work", "vblank_margin",
    "vblank_menu_work", "vblank_gameplay_work", "vblank_gameplay_margin",
    "vblank_worst_scenario",
    "overscan_loop", "overscan_worst",
]


def measure():
    sym = parse_symbols()
    used_r, avail_r = rom_usage()
    used_m, avail_m = ram_usage()
    c = read_constants()
    kernel = TestKernelCycleBudget()
    kernel.setUpClass()
    worst = kernel._simulate(event_line=True)   # event line (worst path)
    best = kernel._simulate(event_line=False)   # non-event line
    vb = measure_vblank_profiles(sym, c)
    overscan_worst = measure_overscan_worst(sym, c)
    timer = c.get("VBLANK_TIMER_VALUE")
    expiry_budget = (timer - 1) * 64
    vblank_work = max(vb["menu_work"], vb["gameplay_work"])
    return {
        "rom_used": used_r,
        "rom_available": avail_r,
        "ram_used": used_m,
        "ram_available": avail_m,
        "scanlines": c.get("FRAME_SCANLINES"),
        "gameplay_scanlines": vb["max_scanlines"],
        "kernel_worst": worst,
        "kernel_best": best,
        "kernel_budget": SCANLINE_BUDGET,
        "kernel_slack": SCANLINE_BUDGET - worst,
        "vblank_timer": timer,
        "vblank_work": vblank_work,
        "vblank_margin": expiry_budget - vblank_work,
        "vblank_menu_work": vb["menu_work"],
        "vblank_gameplay_work": vb["gameplay_work"],
        "vblank_gameplay_margin": expiry_budget - vb["gameplay_work"],
        "vblank_worst_scenario": vb["worst_scenario"],
        "overscan_loop": c.get("OVERSCAN_LOOP_COUNT"),
        "overscan_worst": overscan_worst,
    }


def _boot_cpu(rom, sym, swchb=0x0B):
    sof = sym["StartOfFrame"]
    cpu = Cpu(rom)
    cpu.reset()
    cpu.riot[2] = swchb
    cpu.riot[0] = 0xFF
    cpu.inpt[4] = 0xFF
    cpu.inpt[5] = 0xFF
    for _ in range(3):
        at_sof = cpu.pc == sof
        count = 0
        while count < 2:
            cpu.step()
            if cpu.pc == sof:
                count += 1
                if (at_sof and count == 1) or count == 2:
                    break
    return cpu


def _measure_frame_vblank(cpu, sym):
    """Run one frame from StartOfFrame and return (vblank_work, frame_cycles)."""
    sof = sym["StartOfFrame"]
    wv = sym["WaitVBlank"]
    start = cpu.cycles
    tim_at = None
    work = 0
    prev_pc = cpu.pc
    prev_timer = cpu.timer
    while True:
        before = prev_pc
        cpu.step()
        prev_pc = cpu.pc
        if tim_at is None and cpu.timer > prev_timer + 1000:
            tim_at = cpu.cycles
        prev_timer = cpu.timer
        if tim_at is not None and before == wv and work == 0:
            work = cpu.cycles - tim_at
        if cpu.pc == sof:
            return work, cpu.cycles - start


def measure_vblank_profiles(sym, c):
    """Measure VBLANK work and frame scanlines across menu and gameplay paths."""
    rom = load_rom(ROM_PATH)
    ram = lambda name: sym[name] - 0x80

    def run_scenario(swchb, setup_fn, frames=1):
        cpu = _boot_cpu(rom, sym, swchb=swchb)
        worst_work = 0
        max_cycles = 0
        for f in range(frames):
            setup_fn(cpu, f)
            work, cyc = _measure_frame_vblank(cpu, sym)
            worst_work = max(worst_work, work)
            max_cycles = max(max_cycles, cyc)
        return worst_work, max_cycles

    def setup_menu(cpu, f):
        cpu.ram[ram("game_state")] = 0
        cpu.cxm0p = 0xC0
        cpu.cxm1p = 0xC0

    def setup_2p_no_missiles(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("m_active")] = 0
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF

    def setup_2p_move_fire_stress(cpu, f):
        press = (f % 2 == 0)
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF
        cpu.inpt[4] = 0x00 if press else 0xFF
        cpu.inpt[5] = 0x00 if press else 0xFF
        cpu.cxm0p = 0xC0
        cpu.cxm1p = 0xC0

    def setup_2p_move_2missiles(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("P0Y")] = 81
        cpu.ram[ram("P1Y")] = 82
        cpu.ram[ram("ball_y")] = 91
        cpu.ram[ram("ball_x")] = 78
        cpu.ram[ram("ball_hits")] = 12
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 50
        cpu.ram[ram("m0_y")] = 88
        cpu.ram[ram("m1_x")] = 100
        cpu.ram[ram("m1_y")] = 89
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF

    def setup_2p_buildevents_stress(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("P0Y")] = 0
        cpu.ram[ram("P1Y")] = 5
        cpu.ram[ram("ball_y")] = 5
        cpu.ram[ram("ball_x")] = 5
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 50
        cpu.ram[ram("m0_y")] = 1
        cpu.ram[ram("m1_x")] = 100
        cpu.ram[ram("m1_y")] = 1
        cpu.riot[0] = (~(c["JOY1_DOWN"] | c["JOY2_DOWN"])) & 0xFF

    def setup_2p_high_x(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("P0Y")] = 81
        cpu.ram[ram("P1Y")] = 82
        cpu.ram[ram("ball_y")] = 91
        cpu.ram[ram("ball_x")] = 150
        cpu.ram[ram("ball_dx")] = c["DIR_RIGHT"]
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 150
        cpu.ram[ram("m0_y")] = 88
        cpu.ram[ram("m1_x")] = 150
        cpu.ram[ram("m1_y")] = 89
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF

    def setup_2p_high_x_steep(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 0
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("P0Y")] = 81
        cpu.ram[ram("P1Y")] = 82
        cpu.ram[ram("ball_y")] = 89
        cpu.ram[ram("ball_x")] = 150
        cpu.ram[ram("ball_dx")] = c["DIR_RIGHT"]
        cpu.ram[ram("ball_dy")] = c["DIR_DOWN"]
        cpu.ram[ram("ball_slope")] = c.get("SLOPE_STEEP", 2)
        cpu.ram[ram("ball_suby")] = 0x80
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 150
        cpu.ram[ram("m0_y")] = 88
        cpu.ram[ram("m1_x")] = 150
        cpu.ram[ram("m1_y")] = 89
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF

    def setup_1p_ai_decision(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 1
        cpu.ram[ram("p0_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("p1_hp")] = c["PLAYER_START_HP"]
        cpu.ram[ram("ai_timer")] = 3  # decision frame on next INC
        cpu.ram[ram("ball_dx")] = c["DIR_RIGHT"]
        cpu.ram[ram("ball_x")] = c.get("AI_PREDICT_X_MIN", 72)
        cpu.ram[ram("ball_y")] = 170
        cpu.ram[ram("ball_dy")] = c["DIR_DOWN"]
        cpu.ram[ram("ball_slope")] = c.get("SLOPE_STEEP", 2)
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 40
        cpu.ram[ram("m0_y")] = 88
        cpu.ram[ram("m1_x")] = 90
        cpu.ram[ram("m1_y")] = 89
        cpu.riot[0] = (~c["JOY1_UP"]) & 0xFF

    def setup_score_ko_rebound(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 1
        cpu.ram[ram("p0_hp")] = 1
        cpu.ram[ram("p1_hp")] = 1
        cpu.ram[ram("m_active")] = 3
        cpu.ram[ram("m0_x")] = 50
        cpu.ram[ram("m0_y")] = 88
        cpu.ram[ram("m1_x")] = 100
        cpu.ram[ram("m1_y")] = 89
        cpu.cxm0p = 0x80
        cpu.cxp1fb = 0x40
        cpu.riot[0] = (~(c["JOY1_UP"] | c["JOY2_UP"])) & 0xFF

    def setup_score_goal(cpu, f):
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = 1
        cpu.ram[ram("ball_x")] = c["BALL_X_MAX"]
        cpu.ram[ram("ball_dx")] = c["DIR_RIGHT"]
        cpu.ram[ram("m_active")] = 3

    sw_2p = c["COLOR_BW_BIT"] | c["SELECT_BIT"] | c["RESET_BIT"]
    sw_1p = c["SELECT_BIT"] | c["RESET_BIT"]

    menu_work, menu_cyc = run_scenario(sw_2p, setup_menu, frames=4)
    gameplay_scenarios = [
        ("2p_no_missiles", sw_2p, setup_2p_no_missiles, 2),
        ("2p_move_fire_stress", sw_2p, setup_2p_move_fire_stress, 12),
        ("2p_move_2missiles", sw_2p, setup_2p_move_2missiles, 4),
        ("2p_buildevents_stress", sw_2p, setup_2p_buildevents_stress, 2),
        ("2p_high_x_2missiles", sw_2p, setup_2p_high_x, 2),
        ("2p_high_x_steep_2missiles", sw_2p, setup_2p_high_x_steep, 2),
        ("1p_ai_decision", sw_1p, setup_1p_ai_decision, 4),
        ("score_ko_rebound", sw_2p, setup_score_ko_rebound, 2),
        ("score_goal_reset", sw_2p, setup_score_goal, 2),
    ]

    worst_gp_work = 0
    worst_scenario = "none"
    max_cyc = menu_cyc
    for name, sw, fn, nframes in gameplay_scenarios:
        w, cyc = run_scenario(sw, fn, frames=nframes)
        max_cyc = max(max_cyc, cyc)
        if w > worst_gp_work:
            worst_gp_work = w
            worst_scenario = name

    max_scanlines = (max_cyc + 75) // 76
    return {
        "menu_work": menu_work,
        "gameplay_work": worst_gp_work,
        "worst_scenario": worst_scenario,
        "max_scanlines": max_scanlines,
    }


def measure_overscan_worst(sym, c):
    """Measure worst pre-loop overscan cycles (marker WSYNC -> first loop WSYNC write)."""
    rom = load_rom(ROM_PATH)
    ram = lambda name: sym[name] - 0x80
    sof = sym["StartOfFrame"]
    ow = sym["OverscanWait"]
    kl = sym["KernelLoop"]
    sw_2p = c["COLOR_BW_BIT"] | c["SELECT_BIT"] | c["RESET_BIT"]
    scenarios = [
        (0, 3, 3, 0, 0, 0, 0),
        (0, 3, 3, 0x80, 0x80, 0x40, 0x40),
        (1, 1, 1, 0x80, 0, 0, 0),
        (1, 1, 1, 0x80, 0x80, 0, 0x40),
        (1, 0, 0, 0x80, 0x80, 0, 0),
    ]
    worst = 0
    for gm, p0hp, p1hp, cxm0, cxm1, cxp0, cxp1 in scenarios:
        cpu = _boot_cpu(rom, sym, swchb=sw_2p)
        cpu.ram[ram("game_state")] = 1
        cpu.ram[ram("game_mode")] = gm
        cpu.ram[ram("p0_hp")] = p0hp
        cpu.ram[ram("p1_hp")] = p1hp
        cpu.ram[ram("ball_hits")] = 11
        cpu.ram[ram("ball_dx")] = 1
        cpu.cxm0p = cxm0
        cpu.cxm1p = cxm1
        cpu.cxp0fb = cxp0
        cpu.cxp1fb = cxp1
        k_after_wsync = None
        w_os_before = None
        while True:
            if cpu.pc == ow + 11 and w_os_before is None:
                w_os_before = cpu.cycles
            prev = cpu.pc
            cpu.step()
            if prev == kl:
                k_after_wsync = cpu.cycles
            if cpu.pc == sof:
                break
        if k_after_wsync is not None and w_os_before is not None:
            worst = max(worst, w_os_before - k_after_wsync + 3)
    return worst


def write_latest(m):
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    text = f"""# Wizard Duel - Benchmark

Measured from the assembled build artifacts.

| Metric | Value |
| ------ | ----- |
| ROM used | {m['rom_used']} / {m['rom_used'] + m['rom_available']} bytes |
| RAM used | {m['ram_used']} / {m['ram_used'] + m['ram_available']} bytes |
| Frame scanlines (constant / worst gameplay) | {m['scanlines']} / {m['gameplay_scanlines']} |
| Kernel worst case | {m['kernel_worst']} / {m['kernel_budget']} cycles |
| Kernel best case | {m['kernel_best']} cycles |
| Kernel slack | {m['kernel_slack']} cycles |
| VBLANK timer value | {m['vblank_timer']} |
| VBLANK menu work | {m['vblank_menu_work']} cycles |
| VBLANK gameplay worst work | {m['vblank_gameplay_work']} cycles (`{m['vblank_worst_scenario']}`) |
| VBLANK worst work | {m['vblank_work']} cycles |
| VBLANK effective margin | {m['vblank_margin']} cycles |
| Overscan WSYNC loop | {m['overscan_loop']} (worst pre-loop: {m['overscan_worst']} cycles) |
"""
    LATEST.write_text(text)
    return text


def migrate_history(history_path=HISTORY, fieldnames=FIELDNAMES):
    """Migrate older history rows to the current schema (in place).

    Adds the kernel_slack column (computed as kernel_budget - kernel_worst)
    and the vblank_work / vblank_margin columns (empty for rows measured
    before the emulator modeled realistic branch timing).

    Returns True when a migration was performed.  Existing rows are kept.
    """
    if not history_path.exists():
        return False
    with history_path.open(newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames or []
    missing = [col for col in fieldnames if col not in header]
    if not missing:
        return False
    for row in rows:
        if "kernel_slack" in missing:
            try:
                budget = int(row.get("kernel_budget", ""))
                worst = int(row.get("kernel_worst", ""))
                row["kernel_slack"] = str(budget - worst)
            except (TypeError, ValueError):
                row["kernel_slack"] = ""
        for col in missing:
            row.setdefault(col, "")
    with history_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames,
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return True


def append_history(m):
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    migrate_history(HISTORY, FIELDNAMES)
    # csv never writes a trailing newline after the last row, so a migrated
    # file may not end with one; without this an append would merge onto the
    # final row instead of starting a fresh line.
    if HISTORY.exists() and HISTORY.stat().st_size:
        data = HISTORY.read_bytes()
        if not data.endswith(b"\n"):
            HISTORY.write_bytes(data + b"\n")
    with HISTORY.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES,
                                lineterminator="\n")
        if HISTORY.stat().st_size == 0:
            writer.writeheader()
        writer.writerow({k: m[k] for k in FIELDNAMES})


def update_baseline(m, force=False):
    """Create or refresh the persisted regression baseline.

    The baseline is a deliberate reference point (the Round 1 state).  It is
    only created when missing or explicitly refreshed with --update-baseline,
    so per-branch benchmark runs cannot silently rewrite it.
    """
    if BASELINE.exists() and not force:
        return False
    BASELINE.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")
    return True


def main():
    parser = argparse.ArgumentParser(description="Measure and persist benchmarks")
    parser.add_argument("--history", action="store_true",
                        help="only append to history.csv")
    parser.add_argument("--json", action="store_true",
                        help="print metrics as JSON without persisting")
    parser.add_argument("--update-baseline", action="store_true",
                        help="refresh docs/benchmarks/baseline.json")
    args = parser.parse_args()

    m = measure()
    if args.json:
        print(json.dumps(m, sort_keys=True))
        return

    if args.update_baseline:
        created = update_baseline(m, force=True)
        print(f"Updated baseline {BASELINE}" + (" (created)" if created else ""))
        return

    if args.history:
        append_history(m)
        print(f"Appended benchmark to {HISTORY}")
        return

    append_history(m)
    update_baseline(m, force=False)
    print(write_latest(m).strip())
    print(f"\nUpdated {LATEST}")


if __name__ == "__main__":
    main()