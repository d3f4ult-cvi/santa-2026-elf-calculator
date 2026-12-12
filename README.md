# Santa 2026 — The Elf Calculator

Solution workspace and experimentation pipeline for the **Santa 2026 — The Elf Calculator** optimization challenge (1,000 puzzles, 48 registers, up to 4,096 instructions per program, and large targets up to $10^{15}\text{–}10^{18}$ within a per-puzzle `value_limit`).

## Overview

In the Elf Calculator problem, each puzzle starts with a list of initial register values (`starting_values`), a set of `targets`, a maximum allowed register value (`value_limit`), and a hard cap of `4,096` steps. Valid programs use four integer operations (`+`, `-`, `*`, and exact floor division `/`) while keeping every intermediate and final register value strictly within `0 < val <= value_limit` and hitting every target.

This repository tracks my iterative development of:
* **Simulation & Validation (`simulate_and_validate`, `step_result`):** Enforces register bounds (`0..47`), initialization, exact division rules, `value_limit` bounds, step limits (`<= 4096`), and full target coverage.
* **Candidate Solvers:**
  * *Signed Base-$2^k$ Chunk Solver (`solve_signed_chunks`):* Builds `1` (`x / x`), powers of two up to `2^k`, and decomposes targets using signed base-$2^k$ digits.
  * *Beam Search (`beam_solve_puzzle`):* Explores register-state transitions with log-distance and divisor/multiple heuristics under a per-puzzle time budget.
  * *Target-Driven / Greedy Error Synthesis (`solve_target_driven`, `build_number`):* Combines direct operations, quotient/remainder decomposition, and greedy error reduction toward large targets.
* **Post-Processing & Compression:**
  * *Dead-Code & Trailing-Step Pruning (`prune_dead_instructions`):* Trims instructions after all targets are first produced and backward-slices only instructions needed to feed active targets.
  * *2-to-1 Peephole Optimizer (`fast_peephole_2to1`):* Searches for single instructions that replace two consecutive steps while preserving target validity.
* **Submission Ensembling & Export:** Merges valid candidate programs per puzzle, picks the shortest valid sequence, applies pruning and peephole compression, and exports `submission.csv` (`id,program`).

## Repository Structure

```text
santa-2026-elf-calculator/
├── .gitignore          # Keeps raw competition data and local CSVs out of version control
└── my_solution.ipynb   # Main notebook containing solvers, validator, compressors, and exporter