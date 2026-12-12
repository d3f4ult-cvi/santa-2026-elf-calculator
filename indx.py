from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import math
import os
import random
import time
from typing import Dict, List, Optional, Set, Tuple

Instruction = List  # [op, s1, s2, dst]
OPS = ("+", "-", "*", "/")


def _valid_regs(s1: int, s2: int, dst: int, num_regs: int) -> bool:
  return (
      isinstance(s1, int)
      and isinstance(s2, int)
      and isinstance(dst, int)
      and 0 <= s1 < num_regs
      and 0 <= s2 < num_regs
      and 0 <= dst < num_regs
  )


def eval_step(op: str, a: int, b: int, limit: int) -> Optional[int]:
  if op == "+":
    res = a + b
  elif op == "-":
    res = a - b
  elif op == "*":
    res = a * b
  elif op == "/":
    if b == 0 or a % b != 0:
      return None
    res = a // b
  else:
    return None
  return res if (1 <= res <= limit) else None


def verify_program(
    starts: List[int],
    prog: List[Instruction],
    targets: List[int],
    limit: int,
    num_regs: int = 48,
) -> Optional[int]:
  if not prog or len(prog) > 4096 or len(starts) > num_regs:
    return None
  regs: List[Optional[int]] = [None] * num_regs
  for i, v in enumerate(starts):
    regs[i] = v
  produced: Set[int] = {v for v in regs if v is not None}

  for ins in prog:
    if not (isinstance(ins, list) and len(ins) == 4):
      return None
    op, s1, s2, dst = ins
    if not _valid_regs(s1, s2, dst, num_regs):
      return None
    a, b = regs[s1], regs[s2]
    if a is None or b is None:
      return None
    val = eval_step(op, a, b, limit)
    if val is None:
      return None
    regs[dst] = val
    produced.add(val)

  return len(prog) if all(t in produced for t in targets) else None


def trim_after_all_targets(
    starts: List[int],
    prog: List[Instruction],
    targets: List[int],
    limit: int,
    num_regs: int = 48,
) -> List[Instruction]:
  if len(starts) > num_regs:
    return prog
  regs: List[Optional[int]] = [None] * num_regs
  for i, v in enumerate(starts):
    regs[i] = v
  needed: Set[int] = set(targets) - {v for v in regs if v is not None}
  last_hit = -1
  for idx, ins in enumerate(prog):
    if not (isinstance(ins, list) and len(ins) == 4):
      return prog
    op, s1, s2, dst = ins
    if not _valid_regs(s1, s2, dst, num_regs):
      return prog
    a, b = regs[s1], regs[s2]
    val = eval_step(op, a, b, limit) if (a is not None and b is not None) else None
    if val is None:
      return prog
    regs[dst] = val
    if val in needed:
      needed.discard(val)
      last_hit = idx
      if not needed:
        break
  if not needed and 0 <= last_hit + 1 < len(prog):
    cand = prog[: last_hit + 1]
    if verify_program(starts, cand, targets, limit, num_regs) is not None:
      return cand
  return prog


def _choose_dest(
    regs: List[Optional[int]],
    blocked_regs: Set[int],
    keep_vals: Set[int],
    num_regs: int,
) -> int:
  for r in range(num_regs):
    if r not in blocked_regs and regs[r] is None:
      return r
  for r in range(num_regs):
    if r not in blocked_regs and regs[r] not in keep_vals:
      return r
  for r in range(num_regs):
    if r not in blocked_regs:
      return r
  return max(0, num_regs - 1)


def optimize_one_puzzle(
    pid: str,
    starts: List[int],
    targets: List[int],
    limit: int,
    num_regs: int,
    base_prog: List[Instruction],
    iters: int = 120,
    seed: int = 1,
    time_cap: float = 0.3,
) -> Tuple[str, List[Instruction]]:
  rng = random.Random(seed)
  deadline = time.perf_counter() + time_cap
  best = trim_after_all_targets(starts, base_prog, targets, limit, num_regs)
  best_len = verify_program(starts, best, targets, limit, num_regs) or len(best)
  cur = list(best)
  cur_len = best_len
  keep_vals = set(starts) | set(targets)
  target_set = set(targets)

  for step_i in range(iters):
    if time.perf_counter() > deadline or len(cur) <= 2:
      break
    temp = max(0.05, 1.0 - step_i / max(1, iters))
    cut = rng.randint(0, max(0, len(cur) - 2))

    regs: List[Optional[int]] = [None] * num_regs
    for i, v in enumerate(starts):
      if i < num_regs:
        regs[i] = v
    prefix: List[Instruction] = []
    valid_pref = True
    for ins in cur[:cut]:
      if not (isinstance(ins, list) and len(ins) == 4):
        valid_pref = False
        break
      op, s1, s2, dst = ins
      if not _valid_regs(s1, s2, dst, num_regs):
        valid_pref = False
        break
      a, b = regs[s1], regs[s2]
      val = eval_step(op, a, b, limit) if (a is not None and b is not None) else None
      if val is None:
        valid_pref = False
        break
      regs[dst] = val
      prefix.append([op, s1, s2, dst])
    if not valid_pref:
      continue

    seen_vals = {v for v in regs if v is not None}
    rem = [t for t in targets if t not in seen_vals]
    budget = max(1, best_len - len(prefix) - 1)
    tail: List[Instruction] = []

    for _ in range(budget):
      if not rem or time.perf_counter() > deadline:
        break
      focus = rng.choice(rem)
      avail = [(regs[r], r) for r in range(num_regs) if regs[r] is not None]
      if len(avail) < 2:
        break
      by_near = sorted(avail, key=lambda xv: abs(focus - xv[0]))[:10]
      by_size = sorted(avail, key=lambda xv: xv[0])
      pool = list({r: v for r, v in (by_near + by_size[:2] + by_size[-2:])}.items())

      best_cand_move = None
      for idx_a, (r1, v1) in enumerate(pool):
        for r2, v2 in pool[idx_a:]:
          for op in OPS:
            res = eval_step(op, v1, v2, limit)
            if res is None:
              continue
            rel = min(abs(t - res) / max(1, t) for t in rem)
            hit_b = -20.0 if res in target_set else 0.0
            reuse_b = -0.1 if res in seen_vals else 0.0
            score = hit_b + reuse_b + rel * rng.uniform(0.8, 1.2)
            if best_cand_move is None or score < best_cand_move[0]:
              best_cand_move = (score, op, r1, r2, res)

      if best_cand_move is None:
        break
      _, op, r1, r2, res = best_cand_move
      d_reg = _choose_dest(regs, {r1, r2}, keep_vals, num_regs)
      regs[d_reg] = res
      seen_vals.add(res)
      tail.append([op, r1, r2, d_reg])
      if res in rem:
        rem = [t for t in targets if t not in seen_vals]

    cand = trim_after_all_targets(
        starts, prefix + tail, targets, limit, num_regs
    )
    cand_len = verify_program(starts, cand, targets, limit, num_regs)
    if cand_len is None:
      continue

    if cand_len < best_len:
      best = cand
      best_len = cand_len
      cur = list(cand)
      cur_len = cand_len
    else:
      diff = cand_len - cur_len
      if diff <= 0 or rng.random() < math.exp(-diff / (1.4 * temp)):
        cur = cand
        cur_len = cand_len

  return pid, best


def _worker(
    args: Tuple[str, List[int], List[int], int, int, List[Instruction], int, float]
) -> Tuple[str, List[Instruction]]:
  pid, starts, targets, limit, num_regs, base_prog, seed, time_cap = args
  try:
    return optimize_one_puzzle(
        pid,
        starts,
        targets,
        limit,
        num_regs,
        base_prog,
        iters=120,
        seed=seed,
        time_cap=time_cap,
    )
  except Exception:
    return pid, base_prog


def main(
    puzzles_csv: str = "puzzles.csv",
    optimal_csv: str = "optimal.csv",
    out_csv: str = "from_optimal_opt.csv",
    time_cap_per_puzzle: float = 0.3,
    workers: Optional[int] = None,
) -> None:
  t0 = time.perf_counter()
  puzzles: Dict[str, Tuple[List[int], List[int], int, int]] = {}
  with open(puzzles_csv, "r", encoding="utf-8", newline="") as f:
    for r in csv.DictReader(f):
      pid = r["id"].strip()
      raw_regs = r.get("registers")
      num_regs = int(raw_regs) if (raw_regs and str(raw_regs).strip().isdigit()) else 48
      puzzles[pid] = (
          json.loads(r["starting_values"]),
          json.loads(r["targets"]),
          int(r["value_limit"]),
          max(num_regs, 48),
      )

  base_progs: Dict[str, List[Instruction]] = {}
  with open(optimal_csv, "r", encoding="utf-8", newline="") as f:
    for r in csv.DictReader(f):
      base_progs[r["id"].strip()] = json.loads(r["program"])

  base_total = sum(len(base_progs[pid]) for pid in puzzles)
  n_workers = workers or min(8, os.cpu_count() or 4)
  tasks = [
      (
          pid,
          starts,
          targets,
          limit,
          num_regs,
          base_progs[pid],
          90_000 + i,
          time_cap_per_puzzle,
      )
      for i, (pid, (starts, targets, limit, num_regs)) in enumerate(
          puzzles.items(), start=1
      )
  ]

  out_map: Dict[str, List[Instruction]] = {}
  saved_puzzles = 0
  done = 0

  with ProcessPoolExecutor(max_workers=n_workers) as pool:
    futs = [pool.submit(_worker, t) for t in tasks]
    for fut in as_completed(futs):
      pid, cand = fut.result()
      orig = base_progs[pid]
      starts, targets, limit, num_regs = puzzles[pid]
      if (
          verify_program(starts, cand, targets, limit, num_regs) is not None
          and len(cand) < len(orig)
      ):
        out_map[pid] = cand
        saved_puzzles += 1
      else:
        out_map[pid] = orig
      done += 1
      if done % 250 == 0 or done == len(tasks):
        print(
            f"[{time.perf_counter() - t0:.1f}s] {done}/{len(tasks)} |"
            f" improved puzzles: {saved_puzzles}",
            flush=True,
        )

  total_steps = 0
  with open(out_csv, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["id", "program"])
    for pid in puzzles:
      prog = out_map[pid]
      total_steps += len(prog)
      w.writerow([pid, json.dumps(prog, separators=(",", ":"))])

  print(
      f"\nWrote {out_csv} in {time.perf_counter() - t0:.1f}s | Total steps:"
      f" {total_steps:,} (vs optimal {base_total:,}: {total_steps - base_total:+d})"
  )


if __name__ == "__main__":
  main()