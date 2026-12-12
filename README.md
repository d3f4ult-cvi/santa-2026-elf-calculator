# Santa 2026 — Elf Calculator Solver & Compression Pipeline

> **Reproducible arithmetic synthesis, dead-code elimination, peephole compression, and strict VM validation for the Santa 2026 Elf Calculator challenge.**

---

## Overview

The **Elf Calculator** challenge asks for short, valid instruction sequences across **1,000 puzzles** using a **48-register** virtual machine (`registers 0..47`) within a **4,096-step** budget per puzzle. Each instruction is a 4-tuple `[op, s1, s2, dst]` executing one of four operations (`+`, `-`, `*`, `/`, with exact division `a % b == 0` and strict positive bounds `0 < res <= value_limit`) until every required target value (reaching up to $10^{15}\text{–}10^{18}$) is produced.

This repository (`my_solution.ipynb` + `submission.csv`) focuses on **correctness first, speed second, and step compression third**—ensuring every output program passes full virtual machine simulation (`simulate_and_validate`) while driving total steps down from **124,774** to a verified **124,768** across all 1,000 puzzles.

---

## Repository Structure

```text
├── my_solution.ipynb      # Main reproducible solver, optimizer, and validation notebook
├── submission.csv         # Validated 1,000-row submission output (124,768 total steps)
├── puzzles.csv            # Challenge input dataset (starting_values, targets, value_limit)
├── README.md              # Project documentation and engineering notes
└── .gitignore             # Ignored temporary/local artifacts
```

---

## Problem-Solving Approach & Architecture

### 1. Virtual Machine & Strict Validation (`step_result` & `simulate_and_validate`)
Every candidate instruction sequence is gated by a deterministic simulator before being accepted or written to disk:
* **Bounds & Register Checks:** Verifies `1 <= len(instructions) <= 4096`, register indices in `0..47`, and initialized source registers before reading.
* **Operation Rules:** Enforces `0 < res <= value_limit`, non-zero divisor, and exact integer division (`a % b == 0`) for `/`.
* **Target Coverage:** Tracks all initial and newly produced register values and confirms every puzzle target appears at least once.

### 2. Greedy Target Synthesis (`build_number` & `solve_puzzle`)
To hit large targets efficiently without blowing up the step budget:
* **Register Initialization & Unit Access:** Loads valid starting values into registers and synthesizes `1` via self-division (`r / r`) when helpful for fine-grained adjustments.
* **Multiplicative + Additive/Subtractive Scaling:** Evaluates candidate moves (`*`, `+`, `-`, `/`) toward each target while deduplicating identical register values (`val_to_reg`) so equivalent register aliases don't waste search iterations.
* **Bounded Search Pool & Time Guards:** Restricts the active value pool (`max_pool`) and enforces per-number step caps and wall-clock deadlines so hard targets never stall the pipeline.

### 3. Program Compression & Post-Optimization
Once a valid program is constructed or loaded from candidate runs, multiple compression passes attempt to shrink step count without breaking target reachability:
* **Dead-Instruction Pruning (`prune_dead_instructions`):** Computes the earliest step that produces each target, trims trailing instructions past the final target hit, and runs backward liveness analysis (`live_regs`) to drop instructions whose results are never read toward a target.
* **Value-Alias Rewiring (`rewire_duplicate_values`):** Redirects source reads to the earliest register already holding that exact value, exposing earlier instructions that become redundant.
* **2-to-1 Peephole & Window Shrinking (`fast_peephole_2to1` / `shrink_windows`):** Tests replacing adjacent instruction pairs (and short sliding windows on longer puzzles) with a single instruction when `simulate_and_validate` still passes.
* **Single-Step Deletion Probe (`try_drop_any_single_step`):** Probes backward instruction removal on candidate programs to confirm no standalone instruction can be dropped outright.

---

## Bottlenecks & How They Were Solved

| Bottleneck | Root Cause | Fix Applied |
| :--- | :--- | :--- |
| **10+ minute hangs during synthesis** | Unbounded nested loops over all register pairs and high per-target step caps on large targets | Deduplicated register values, bounded the candidate pool (`max_pool`), and added per-puzzle time/step limits |
| **20+ minute peephole blowup** | Testing `active_regs × active_regs × 4 ops × 48 dst` with full re-simulation per step | Narrowed destination candidates, deduplicated source values, added a per-puzzle time cap, and printed progress every 100 rows |
| **Silent / empty outputs on tight caps** | Aborting an entire puzzle on a single missed target or skipping progress logs | Logged incremental progress (`100/1000`), preserved valid baselines, and gated every edit on `simulate_and_validate` |

---

## Diagnostic Findings & Score Progression

Analyzing candidate runs (`work4.csv`, `work6.csv`, `work9.csv`, `work10.csv`, `work11.csv`) highlighted key structural patterns:
* **Scaling vs. Pure Addition/Subtraction:** Balanced `*`, `+`, and `-` usage (~32%–34% each, with ~2.5% exact `/`) keeps step counts compact (max **265** steps in the `124,768` set), whereas heavy `+`/`-` reliance inflates totals (up to **353,802** steps and **764** max steps in `work6.csv`).
* **Register Footprint:** Programs actively use registers across the full `0..47` range, making safe destination selection essential.
* **Step Progression:**
  * Previous benchmark: **124,774** steps
  * Current validated pipeline (`submission.csv`): **124,768** steps (**-6 steps**, `1000/1000` valid puzzles)
  * Medal target zone: **124,767** (bronze threshold) / **124,766** (1–2 steps below current best)

---

## Running `my_solution.ipynb`

1. Open `my_solution.ipynb` in Jupyter / VS Code with `puzzles.csv` in the working directory.
2. Run all cells to synthesize, compress, and validate programs across all 1,000 puzzles.
3. Verify the summary output confirms **`1000/1000` valid puzzles** and writes an up-to-date `submission.csv` before uploading to Kaggle.