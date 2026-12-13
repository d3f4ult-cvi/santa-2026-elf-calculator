from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import os
import random
import sys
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


def prune_dead_steps(
    starts: List[int],
    prog: List[Instruction],
    targets: List[int],
    limit: int,
    num_regs: int,
) -> List[Instruction]:
  best = trim_after_all_targets(starts, prog, targets, limit, num_regs)
  best_len = verify_program(starts, best, targets, limit, num_regs) or len(best)

  changed = True
  while changed and len(best) > 1:
    changed = False
    states: List[List[Optional[int]]] = []
    regs: List[Optional[int]] = [None] * num_regs
    for i, v in enumerate(starts):
      if i < num_regs:
        regs[i] = v
    ok = True
    for ins in best:
      if not (isinstance(ins, list) and len(ins) == 4):
        ok = False
        break
      op, s1, s2, dst = ins
      if not _valid_regs(s1, s2, dst, num_regs):
        ok = False
        break
      a, b = regs[s1], regs[s2]
      val = eval_step(op, a, b, limit) if (a is not None and b is not None) else None
      if val is None:
        ok = False
        break
      states.append(list(regs))
      regs[dst] = val
    if not ok:
      break

    live_regs: Set[int] = set()
    needed_vals: Set[int] = set(targets) - {v for v in starts if v is not None}
    for idx in range(len(best) - 1, -1, -1):
      op, s1, s2, dst = best[idx]
      pre = states[idx]
      val = eval_step(op, pre[s1], pre[s2], limit)  # type: ignore[arg-type]
      if (dst not in live_regs) and (val not in needed_vals):
        trial = best[:idx] + best[idx + 1 :]
        trial = trim_after_all_targets(starts, trial, targets, limit, num_regs)
        t_len = verify_program(starts, trial, targets, limit, num_regs)
        if t_len is not None and t_len < best_len:
          best = trial
          best_len = t_len
          changed = True
          break
      if val in needed_vals:
        needed_vals.discard(val)
      live_regs.discard(dst)
      live_regs.add(s1)
      live_regs.add(s2)

  return best


def _trace_states(
    starts: List[int], prog: List[Instruction], limit: int, num_regs: int
) -> Optional[List[List[Optional[int]]]]:
  if len(starts) > num_regs:
    return None
  regs: List[Optional[int]] = [None] * num_regs
  for i, v in enumerate(starts):
    regs[i] = v
  states = [list(regs)]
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
    states.append(list(regs))
  return states


def _cse_and_prune(
    starts: List[int],
    prog: List[Instruction],
    targets: List[int],
    limit: int,
    num_regs: int,
) -> List[Instruction]:
  best = prune_dead_steps(starts, prog, targets, limit, num_regs)
  best_len = verify_program(starts, best, targets, limit, num_regs)
  if best_len is None:
    return prog

  improved = True
  iters = 0
  while improved and iters < 25 and len(best) > 1:
    improved = False
    iters += 1
    states = _trace_states(starts, best, limit, num_regs)
    if states is None:
      break
    for idx in range(len(best)):
      _, s1, s2, _ = best[idx]
      pre = states[idx]
      val_map: Dict[int, int] = {}
      for r, v in enumerate(pre):
        if v is not None and v not in val_map:
          val_map[v] = r
      for slot, s_reg in ((1, s1), (2, s2)):
        cur_v = pre[s_reg]
        if cur_v is None:
          continue
        alt_r = val_map.get(cur_v)
        if alt_r is not None and alt_r != s_reg:
          trial = [list(x) for x in best]
          trial[idx][slot] = alt_r
          trial = prune_dead_steps(starts, trial, targets, limit, num_regs)
          t_len = verify_program(starts, trial, targets, limit, num_regs)
          if t_len is not None and t_len < best_len:
            best = trial
            best_len = t_len
            improved = True
            break
      if improved:
        break
  return best


def _pick_dst(
    regs: List[Optional[int]],
    blocked: Set[int],
    protect: Set[int],
    num_regs: int,
    rng: random.Random,
) -> int:
  for r in range(num_regs):
    if r not in blocked and regs[r] is None:
      return r
  cands = [
      r for r in range(num_regs) if r not in blocked and regs[r] not in protect
  ]
  if cands:
    return rng.choice(cands)
  fallback = [r for r in range(num_regs) if r not in blocked]
  return rng.choice(fallback) if fallback else max(0, num_regs - 1)


def _live_out_for_window(
    prog: List[Instruction],
    states: List[List[Optional[int]]],
    s_idx: int,
    e_idx: int,
    targets: List[int],
) -> List[int]:
  avail_start = {v for v in states[s_idx] if v is not None}
  seen_end = {v for v in states[e_idx] if v is not None}
  live: Set[int] = {
      t for t in targets if t not in avail_start and t not in seen_end
  }
  written_suffix: Set[int] = set()
  for ins in prog[e_idx:]:
    _, s1, s2, dst = ins
    for r in (s1, s2):
      if r not in written_suffix:
        v = states[e_idx][r]
        if v is not None and v not in avail_start:
          live.add(v)
    written_suffix.add(dst)
  return sorted(live, reverse=True)


def _exact_1step_hit(
    avail: List[Tuple[int, int]], goal: int, limit: int
) -> Optional[Tuple[str, int, int]]:
  for i, (r1, v1) in enumerate(avail):
    for r2, v2 in avail[i:]:
      for op in OPS:
        pairs = (
            [(r1, v1, r2, v2)]
            if op in ("+", "*") or r1 == r2
            else [(r1, v1, r2, v2), (r2, v2, r1, v1)]
        )
        for a_r, a_v, b_r, b_v in pairs:
          if eval_step(op, a_v, b_v, limit) == goal:
            return (op, a_r, b_r)
  return None


def _synth_block(
    start_regs: List[Optional[int]],
    live_out: List[int],
    max_steps: int,
    limit: int,
    num_regs: int,
    protect: Set[int],
    rng: random.Random,
    deadline: float,
) -> Optional[List[Instruction]]:
  if not live_out:
    return []
  live_set = set(live_out)
  init_seen = {v for v in start_regs if v is not None}
  if live_set.issubset(init_seen):
    return []

  if len(live_out) == 1 and max_steps >= 1:
    avail0 = [
        (r, start_regs[r]) for r in range(num_regs) if start_regs[r] is not None
    ]
    hit1 = _exact_1step_hit(avail0, live_out[0], limit)
    if hit1 is not None:
      op1, r1, r2 = hit1
      dst1 = _pick_dst(start_regs, {r1, r2}, protect, num_regs, rng)
      return [[op1, r1, r2, dst1]]

  beam: List[Tuple[float, List[Optional[int]], Set[int], List[Instruction]]] = [
      (0.0, list(start_regs), set(init_seen), [])
  ]
  beam_width = 14

  for _ in range(max_steps):
    if time.perf_counter() > deadline:
      break
    next_states: List[
        Tuple[float, List[Optional[int]], Set[int], List[Instruction]]
    ] = []

    for _, regs, seen, steps in beam:
      rem = [v for v in live_out if v not in seen]
      if not rem:
        return steps
      avail = [(r, regs[r]) for r in range(num_regs) if regs[r] is not None]
      if len(avail) < 2:
        continue

      goals: Set[int] = set(rem)
      for g in rem[:4]:
        for _, v in avail[:14]:
          if v > 0:
            if 1 <= g - v <= limit:
              goals.add(g - v)
            if 1 <= v - g <= limit:
              goals.add(v - g)
            if g % v == 0 and 1 <= g // v <= limit:
              goals.add(g // v)
            if g * v <= limit:
              goals.add(g * v)

      pool = sorted(
          avail, key=lambda rv: min(abs(x - rv[1]) for x in goals)
      )[:14]
      step_cands: List[Tuple[float, str, int, int, int]] = []
      for i, (r1, v1) in enumerate(pool):
        for r2, v2 in pool[i:]:
          for op in OPS:
            pairs = (
                [(r1, v1, r2, v2)]
                if op in ("+", "*") or r1 == r2
                else [(r1, v1, r2, v2), (r2, v2, r1, v1)]
            )
            for a_r, a_v, b_r, b_v in pairs:
              res = eval_step(op, a_v, b_v, limit)
              if res is None:
                continue
              if res in rem:
                sc = -500.0
              elif res in goals and res not in seen:
                sc = -40.0
              else:
                sc = min(abs(g - res) / max(1, g) for g in rem) * rng.uniform(
                    0.85, 1.15
                )
              step_cands.append((sc, op, a_r, b_r, res))

      step_cands.sort(key=lambda x: x[0])
      for _, op, s1, s2, res in step_cands[:4]:
        dst = _pick_dst(regs, {s1, s2}, protect, num_regs, rng)
        n_regs = list(regs)
        n_regs[dst] = res
        n_seen = set(seen)
        n_seen.add(res)
        n_steps = steps + [[op, s1, s2, dst]]
        if live_set.issubset(n_seen):
          return n_steps
        n_rem = sum(1 for v in live_out if v not in n_seen)
        next_states.append(
            (n_rem * 100.0 + len(n_steps) * 2.0, n_regs, n_seen, n_steps)
        )

    if not next_states:
      break
    next_states.sort(key=lambda x: x[0])
    dedup: List[Tuple[float, List[Optional[int]], Set[int], List[Instruction]]] = []
    seen_sigs: Set[Tuple[int, Tuple[int, ...]]] = set()
    for item in next_states:
      sig = (len(item[2]), tuple(sorted(v for v in item[2] if v in live_set)))
      if sig not in seen_sigs:
        seen_sigs.add(sig)
        dedup.append(item)
      if len(dedup) >= beam_width:
        break
    beam = dedup

  for _, _, seen, steps in beam:
    if live_set.issubset(seen):
      return steps
  return None


def optimize_puzzle_deep(
    starts: List[int],
    prog: List[Instruction],
    targets: List[int],
    limit: int,
    num_regs: int,
    seed: int,
    time_cap: float,
) -> List[Instruction]:
  rng = random.Random(seed)
  deadline = time.perf_counter() + time_cap
  best = _cse_and_prune(starts, prog, targets, limit, num_regs)
  best_len = verify_program(starts, best, targets, limit, num_regs)
  if best_len is None:
    return prog

  protect = set(starts) | set(targets)
  iters = 0
  while iters < 900 and time.perf_counter() < deadline and len(best) > 3:
    iters += 1
    states = _trace_states(starts, best, limit, num_regs)
    if states is None:
      break

    win = rng.choice((3, 4, 5, 6, 7, 8, 9, 10))
    if len(best) < win:
      continue
    s_idx = rng.randint(0, len(best) - win)
    e_idx = s_idx + win
    live_out = _live_out_for_window(best, states, s_idx, e_idx, targets)
    if len(live_out) > 5:
      continue

    for target_len in (win - 1, win - 2):
      if target_len < 1 or time.perf_counter() > deadline:
        break
      repl = _synth_block(
          states[s_idx],
          live_out,
          target_len,
          limit,
          num_regs,
          protect,
          rng,
          deadline,
      )
      if repl is not None and len(repl) < win:
        cand = best[:s_idx] + repl + best[e_idx:]
        cand = _cse_and_prune(starts, cand, targets, limit, num_regs)
        c_len = verify_program(starts, cand, targets, limit, num_regs)
        if c_len is not None and c_len < best_len:
          best = cand
          best_len = c_len
          break

  return best


def _worker(
    args: Tuple[str, List[int], List[int], int, int, List[Instruction], int, float]
) -> Tuple[str, List[Instruction]]:
  pid, starts, targets, limit, num_regs, base_prog, seed, cap = args
  try:
    return pid, optimize_puzzle_deep(
        starts, base_prog, targets, limit, num_regs, seed=seed, time_cap=cap
    )
  except Exception:
    return pid, base_prog


def main(
    base_csv: str = "next_target.csv",
    puzzles_csv: str = "puzzles.csv",
    out_csv: str = "sub_124498_opt.csv",
    workers: Optional[int] = None,
) -> None:
  if not os.path.exists(puzzles_csv):
    print(
        f"Missing {puzzles_csv}. Pass puzzles.csv path as 2nd argument: "
        f"python push_further_124498.py {base_csv} <path_to_puzzles.csv> {out_csv}",
        file=sys.stderr,
    )
    sys.exit(1)

  t0 = time.perf_counter()
  puzzles: Dict[str, Tuple[List[int], List[int], int, int]] = {}
  with open(puzzles_csv, "r", encoding="utf-8", newline="") as f:
    for r in csv.DictReader(f):
      pid = r["id"].strip()
      raw_regs = r.get("registers")
      num_regs = (
          int(raw_regs)
          if (raw_regs and str(raw_regs).strip().isdigit())
          else 48
      )
      puzzles[pid] = (
          json.loads(r["starting_values"]),
          json.loads(r["targets"]),
          int(r["value_limit"]),
          max(num_regs, 48),
      )

  base_progs: Dict[str, List[Instruction]] = {}
  with open(base_csv, "r", encoding="utf-8", newline="") as f:
    for r in csv.DictReader(f):
      base_progs[r["id"].strip()] = json.loads(r["program"])

  base_total = sum(len(base_progs[pid]) for pid in puzzles)
  hot_pids = {"scored_0848", "scored_0932"}
  ordered_pids = sorted(
      puzzles.keys(), key=lambda k: len(base_progs[k]), reverse=True
  )

  n_workers = workers or min(8, os.cpu_count() or 4)
  tasks = []
  for i, pid in enumerate(ordered_pids, start=1):
    plen = len(base_progs[pid])
    if pid in hot_pids:
      cap = 2.0
    elif plen >= 180:
      cap = 0.90
    elif plen >= 140:
      cap = 0.40
    else:
      cap = 0.15
    tasks.append(
        (pid, *puzzles[pid], base_progs[pid], 2_500_000 + i * 53, cap)
    )

  out_map: Dict[str, List[Instruction]] = dict(base_progs)
  improved = 0
  done = 0

  with ProcessPoolExecutor(max_workers=n_workers) as pool:
    futs = [pool.submit(_worker, t) for t in tasks]
    for fut in as_completed(futs):
      pid, cand = fut.result()
      orig = base_progs[pid]
      starts, targets, limit, num_regs = puzzles[pid]
      c_len = verify_program(starts, cand, targets, limit, num_regs)
      if c_len is not None and c_len < len(orig):
        out_map[pid] = cand
        improved += 1
      done += 1
      if done % 250 == 0 or done == len(tasks):
        print(
            f"[{time.perf_counter() - t0:.1f}s] {done}/{len(tasks)} | improved: {improved}",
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
      f"\nWrote {out_csv} in {time.perf_counter() - t0:.1f}s | "
      f"Total steps: {total_steps:,} (vs {base_csv} {base_total:,}: {total_steps - base_total:+d} across {improved} puzzles)"
  )


if __name__ == "__main__":
  arg_base = sys.argv[1] if len(sys.argv) > 1 else "next_target.csv"
  arg_puz = sys.argv[2] if len(sys.argv) > 2 else "puzzles.csv"
  arg_out = sys.argv[3] if len(sys.argv) > 3 else "sub_124498_opt.csv"
  main(base_csv=arg_base, puzzles_csv=arg_puz, out_csv=arg_out)