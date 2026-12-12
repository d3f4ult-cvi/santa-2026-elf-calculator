# Santa 2026 - The Elf Calculator

A standalone Python optimization pipeline for **Santa 2026 - The Elf Calculator** across **1,000** puzzles (`puzzles.csv`), built around strict program verification, register bounds safety, dead-instruction trimming, and parallel local/annealed search.

## Competition Rules & Execution Model
- Each puzzle starts with `starting_values` loaded into a register bank of size `R` (default `48`, indices `0..47`), `targets` values to produce, and a `value_limit` upper bound.
- Each instruction has the form `[op, s1, s2, dst]` where `op` is in `{"+", "-", "*", "/"}` and `0 <= s1, s2, dst < R`.
- Valid arithmetic operations:
  - `+`: `a + b`
  - `-`: `a - b`
  - `*`: `a * b`
  - `/`: `a // b` only when `b != 0` and `a % b == 0`
- Every generated value must satisfy `1 <= val <= value_limit`, total program length must be in `1..4096`, source registers must already hold non-`None` values, and every value in `targets` must appear at least once.

## How the Code Works
- `verify_program`: Replays an entire instruction sequence from scratch against `starting_values`, `targets`, `value_limit`, and register count `R`; returns `len(prog)` if completely valid or `None` if any rule fails.
- `_valid_regs`: Verifies integer types and `[0, num_regs)` bounds for `s1`, `s2`, and `dst` before indexing registers in search/trimming helpers to prevent `IndexError` worker crashes.
- `trim_after_all_targets`: Tracks the earliest step where all required target values have been produced, slices off trailing instructions after that point, and re-runs `verify_program` before accepting the shortened program.
- `_choose_dest`: Chooses a destination register `dst` outside `{s1, s2}`, preferring empty (`None`) slots first, then registers holding non-protected values (preserving `starting_values` and `targets` when possible), with a safe fallback register.
- `try_drop_instructions`: Tests removing single instructions during replay, skips steps whose operands or protected values are already satisfied, and attempts short arithmetic bridges toward any missing targets.
- `anneal_from_prefix`: Cuts a program at a random prefix index, replays the prefix deterministically, and searches a candidate pool (values nearest to remaining targets plus smallest/largest available values) with target/helper bonuses and temperature-based acceptance.
- `ProcessPoolExecutor` + monotonic best-only update: Evaluates puzzles in parallel across worker processes and only keeps strictly shorter valid programs (`len(cand) < len(orig)`).

## Approaches & Results
- **Local search and prefix annealing from `work14.csv` (124,761 steps):** Completed cleanly (`1000/1000` valid) with `+0` net reduction across full sweeps, showing how tightly coupled helper chains are against small local edits.
- **Single-step drop + bridge repair:** Confirmed that dropping a single helper step frequently breaks downstream dependencies unless an alternative chain produces the missing values in fewer steps.
- **Starting from lower baselines (`drawn.csv` at 124,758 steps / `optimal.csv`):** Preserves lower per-puzzle instruction counts monotonically while guarding register indices in worker passes.
- **Scaling to 122,000:** Requires saving `2,761` total steps from `124,761` (`2.761` steps per puzzle on average) or `2,758` total steps from `124,758` (`2.758` steps per puzzle on average).

## Running & Pushing to Git in PowerShell
Run multiprocessing scripts as standalone `.py` files from PowerShell rather than inside a notebook kernel:

```powershell
cd "C:\Users\user\Desktop\Santa2026 - Elf Calculator"
python indx.py
git status
git add .
git commit -m "Add Elf Calculator optimizer and README"
git push