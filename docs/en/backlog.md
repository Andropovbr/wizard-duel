# Wizard Duel — Backlog & Future Evolution Notes

This document tracks candidate gameplay and engineering evolutions identified
during development rounds. Entries here are **not** committed requirements;
each item should be evaluated independently for ROM/RAM, VBLANK/Overscan
timing, and gameplay balance before implementation.

---

## 1. Extreme Paddle Rebounds (5-Zone Contact Expansion)

**Logged in:** Round 17 (Paddle Speed Balancing)  
**Status:** Implemented in Round 19B (`3/4/5/4/3` zones, `SLOPE_STEEP = 2` at `1.50:1`; see [extreme-rebounds-study.md](extreme-rebounds-study.md))

### Motivation

Round 16B introduced three deterministic paddle contact zones (`top`, `center`,
`bottom`) with `~1.00:1` diagonals and `~0.25:1` quasi-horizontal trajectories.
Round 17 balanced paddle mobility to `1.5` scanlines/frame, making standard
diagonals reachable while preserving defensive challenge at higher speeds.

A natural next tactical layer is allowing skilled players to intentionally use
the **top and bottom arena walls** for sharper bank shots, similar to classic
Pong edge rebounds.

### Proposed Study Scope

- Evaluate expanding paddle contact geometry (`u in [0, 18]`) from **3 zones to
  5 zones**:
  - Extreme top (`u` near `0`) -> steeper upward diagonal (e.g., `> 1.00:1` or
    `1.50:1` / `2.00:1` vertical-to-horizontal ratio)
  - Intermediate top -> moderate upward diagonal
  - Center -> quasi-horizontal (`SLOPE_FLAT`)
  - Intermediate bottom -> moderate downward diagonal
  - Extreme bottom (`u` near `18`) -> steeper downward diagonal
- Assess Atari 2600 hardware implications:
  - Vertical step sizes > `2` scanlines/frame and mirror wall reflection safety
    at `BALL_Y_MIN` (`0`) and `BALL_Y_MAX` (`183`).
  - Interaction with progressive horizontal acceleration (`ball_hits = 0..12`,
    `1.00..2.00 px/frame`) so extreme shots do not tunnel past paddles or walls.
  - Overscan timing inside `ApplyBallRebound` (`(K+380, K+456]` window) and
    `ball_slope` encoding (`0..2` fits inside existing `ball_slope` byte with
    zero extra RAM).
  - Impact on 1P AI beatability at lower speed tiers (`ball_hits = 0..6`), where
    `1.5` scanlines/frame AI currently defends standard `1.00:1` shots reliably.
